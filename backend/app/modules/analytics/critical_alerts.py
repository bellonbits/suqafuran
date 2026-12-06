"""Event-Driven Immediate Critical Alert Dispatcher for Suqafuran.

Evaluates live platform, authentication, email, traffic, database, Redis, and Celery
health signals and dispatches immediate branded HTML alert emails via Resend (with
SMTP fallback) rather than waiting for the next scheduled intelligence report.

Security & Anti-Storm Guarantees:
- Per-alert cooldown deduplication (default 30 minutes) stored in analytics_critical_alert_log.
- Strictly zero OTP codes, passwords, reset tokens, or private message contents.
- Never fabricates metrics; evaluates only real PostgreSQL, Redis, and Prometheus telemetry.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape
import logging
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import text
from sqlmodel import Session, select

from app.core.config import settings
from app.modules.analytics.models import (
    AnalyticsCriticalAlertLog,
    AnalyticsReportHistory,
    AnalyticsReportSchedule,
)
from app.modules.analytics.reporting import (
    EAT_TZ,
    _default_cc,
    _default_recipients,
    _dialect_supports_concat,
    _parse_email_list,
    ensure_default_schedules,
)
from app.modules.analytics.session_manager import session_manager
from app.services.email_strategies import email_dispatcher

logger = logging.getLogger(__name__)


def _resolve_alert_recipients(db: Session) -> Tuple[List[str], List[str]]:
    """Use configured recipients from schedules (morning/midday/evening union) or default env."""
    try:
        schedules = ensure_default_schedules(db)
        recips: List[str] = []
        ccs: List[str] = []
        for s in schedules:
            for r in _parse_email_list(s.recipients):
                if r.lower() not in {x.lower() for x in recips}:
                    recips.append(r)
            for c in _parse_email_list(s.cc_recipients):
                if c.lower() not in {x.lower() for x in ccs}:
                    ccs.append(c)
        if recips:
            return recips, ccs
    except Exception:
        pass
    return _default_recipients(), _default_cc()


def render_critical_alert_html(
    *,
    alert_type: str,
    severity: str,
    title: str,
    summary: str,
    metric_snapshot: Dict[str, Any],
    triggered_at_utc: datetime,
    grafana_url: Optional[str] = None,
) -> Tuple[str, str]:
    """Render an accessible, high-contrast Suqafuran critical alert HTML email."""
    g_url = (grafana_url or settings.GRAFANA_PUBLIC_URL or "https://monitor.suqafuran.com").rstrip("/")
    dt_aware = triggered_at_utc if triggered_at_utc.tzinfo else triggered_at_utc.replace(tzinfo=timezone.utc)
    ts_eat = dt_aware.astimezone(EAT_TZ).strftime("%a, %d %b %Y %H:%M:%S EAT")

    is_crit = severity.lower() == "critical"
    accent_bar = "#b91c1c" if is_crit else "#b45309"
    pill_bg = "#fee2e2" if is_crit else "#fef3c7"
    pill_fg = "#7f1d1d" if is_crit else "#78350f"
    pill_border = "#fca5a5" if is_crit else "#fcd34d"
    sev_icon = "&#9888;" if is_crit else "&#9889;"
    sev_label = "Critical Alert" if is_crit else "Warning Alert"

    subject = f"[Suqafuran {sev_label}] {title}"

    rows_html = "".join(
        f"""
        <tr>
          <th scope="row" align="left" style="padding:10px 14px;font-size:13px;font-weight:600;color:#334155;border-bottom:1px solid #e2e8f0;background:#f8fafc;width:48%;">{escape(str(k).replace('_', ' ').title())}</th>
          <td style="padding:10px 14px;font-size:13px;font-weight:700;color:#0f172a;border-bottom:1px solid #e2e8f0;font-variant-numeric:tabular-nums;overflow-wrap:break-word;">{escape(str(v))}</td>
        </tr>
        """
        for k, v in (metric_snapshot or {}).items()
    )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="color-scheme" content="light dark" />
  <title>{escape(subject)}</title>
  <style>
    :root {{ color-scheme: light dark; }}
    body {{ margin: 0; padding: 0; line-height: 1.5; text-align: start; }}
    h1 {{ text-wrap: balance; }}
    @media (forced-colors: active) {{
      .alert-shell, .alert-table {{ border: 1px solid CanvasText !important; }}
      .alert-cta {{ border: 2px solid ButtonText !important; }}
    }}
  </style>
</head>
<body style="margin:0;padding:0;background:#f1f5f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#0f172a;line-height:1.5;">
  <table width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#f1f5f9;padding:24px 12px;">
    <tr>
      <td align="center">
        <table width="620" cellpadding="0" cellspacing="0" border="0" class="alert-shell" style="max-width:620px;width:100%;background:#ffffff;border-radius:16px;overflow:hidden;border:1px solid #cbd5e1;box-shadow:0 4px 20px rgba(15,23,42,0.08);">
          <tr>
            <td style="height:4px;background:{accent_bar};font-size:0;line-height:0;">&nbsp;</td>
          </tr>
          <tr>
            <td style="padding:24px 28px 18px 28px;border-bottom:1px solid #e2e8f0;">
              <table width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:14px;">
                <tr>
                  <td valign="middle">
                    <img src="https://suqafuran.com/icon1.png" alt="Suqafuran" width="103" height="32" style="display:block;height:32px;width:auto;max-width:120px;border:0;" />
                  </td>
                  <td align="right" valign="middle">
                    <span style="display:inline-block;padding:4px 11px;border-radius:999px;background:{pill_bg};color:{pill_fg};border:1px solid {pill_border};font-size:12px;font-weight:700;line-height:1.2;">{sev_icon} {escape(sev_label)}</span>
                  </td>
                </tr>
              </table>
              <div style="font-size:12px;color:#475569;font-weight:600;">{escape(alert_type.replace('_', ' ').title())}</div>
              <h1 style="margin:6px 0 6px 0;font-size:22px;font-weight:800;line-height:1.3;color:#0f172a;letter-spacing:-0.02em;">{escape(title)}</h1>
              <div style="font-size:13px;color:#475569;">Detected at <strong style="color:#0f172a;">{escape(ts_eat)}</strong></div>
            </td>
          </tr>
          <tr>
            <td style="padding:22px 28px;">
              <div style="background:#fef2f2;border:1px solid #fca5a5;border-left:4px solid {accent_bar};padding:14px 16px;border-radius:10px;font-size:14px;color:#7f1d1d;line-height:1.55;">
                {escape(summary)}
              </div>
              <div style="font-size:14px;font-weight:700;color:#0f172a;margin:20px 0 10px 0;">Observed Telemetry</div>
              <table width="100%" cellpadding="0" cellspacing="0" border="0" class="alert-table" style="border:1px solid #cbd5e1;border-radius:10px;overflow:hidden;border-collapse:separate;">
                <tbody>{rows_html}</tbody>
              </table>
              <div style="text-align:center;margin-top:24px;">
                <a href="{escape(g_url)}" class="alert-cta" style="display:inline-block;background:#c2410c;color:#ffffff;text-decoration:none;font-size:15px;font-weight:700;padding:14px 28px;border-radius:10px;line-height:1.2;">
                  Investigate on Grafana &rarr;
                </a>
              </div>
            </td>
          </tr>
          <tr>
            <td style="background:#f8fafc;border-top:1px solid #e2e8f0;padding:16px 28px;text-align:center;font-size:12px;color:#475569;line-height:1.55;">
              <strong style="color:#0f172a;">Suqafuran Immediate Critical Alerting</strong> &bull; Contains operational telemetry only (zero OTPs, passwords, reset tokens, or private message content).
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""
    return subject, html


def dispatch_immediate_critical_alert(
    db: Session,
    *,
    alert_type: str,
    title: str,
    summary: str,
    metric_snapshot: Dict[str, Any],
    severity: str = "critical",
    cooldown_minutes: int = 30,
    now_utc: Optional[datetime] = None,
    recipients_override: Optional[List[str]] = None,
    cc_override: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Send an immediate event-driven critical alert email with cooldown deduplication."""
    ref_utc = now_utc or datetime.now(timezone.utc)
    if ref_utc.tzinfo is None:
        ref_utc = ref_utc.replace(tzinfo=timezone.utc)

    alert_key = f"{alert_type}:{severity}"
    cutoff = ref_utc - timedelta(minutes=max(1, cooldown_minutes))

    recent = db.exec(
        select(AnalyticsCriticalAlertLog)
        .where(
            AnalyticsCriticalAlertLog.alert_key == alert_key,
            AnalyticsCriticalAlertLog.status == "sent",
            AnalyticsCriticalAlertLog.triggered_at >= cutoff,
        )
        .order_by(AnalyticsCriticalAlertLog.triggered_at.desc())
    ).first()

    recipients, cc_list = _resolve_alert_recipients(db)
    if recipients_override:
        recipients = _parse_email_list(recipients_override) or recipients
    if cc_override is not None:
        cc_list = _parse_email_list(cc_override)

    if recent is not None:
        log_row = AnalyticsCriticalAlertLog(
            alert_key=alert_key,
            alert_type=alert_type,
            severity=severity,
            title=title[:200],
            summary=summary,
            metric_snapshot=metric_snapshot,
            recipients=recipients,
            cc_recipients=cc_list,
            status="suppressed_cooldown",
            triggered_at=ref_utc,
        )
        db.add(log_row)
        db.commit()
        return {
            "status": "suppressed_cooldown",
            "alert_type": alert_type,
            "alert_key": alert_key,
            "last_sent_at": recent.dispatched_at.isoformat() if recent.dispatched_at else None,
        }

    subject, html_body = render_critical_alert_html(
        alert_type=alert_type,
        severity=severity,
        title=title,
        summary=summary,
        metric_snapshot=metric_snapshot,
        triggered_at_utc=ref_utc,
    )

    all_ok = True
    providers: List[str] = []
    msg_ids: List[str] = []
    errors: List[str] = []
    for idx, rcpt in enumerate(recipients):
        ok, provider, err = email_dispatcher.dispatch(
            to_email=rcpt,
            subject=subject,
            html_content=html_body,
            preferred_provider="resend",
            cc=cc_list if idx == 0 else None,
        )
        if ok:
            providers.append(provider)
            mid = getattr(email_dispatcher, "last_message_id", None)
            if mid:
                msg_ids.append(str(mid))
        else:
            all_ok = False
            errors.append(f"{rcpt}: {err}")

    log_row = AnalyticsCriticalAlertLog(
        alert_key=alert_key,
        alert_type=alert_type,
        severity=severity,
        title=title[:200],
        summary=summary,
        metric_snapshot=metric_snapshot,
        recipients=recipients,
        cc_recipients=cc_list,
        status="sent" if all_ok else "failed",
        provider_used=",".join(dict.fromkeys(providers)) if providers else None,
        provider_message_id=",".join(msg_ids)[:128] if msg_ids else None,
        error_message=" | ".join(errors)[:2000] if errors else None,
        triggered_at=ref_utc,
        dispatched_at=datetime.now(timezone.utc) if all_ok else None,
    )
    db.add(log_row)
    db.commit()
    db.refresh(log_row)

    return {
        "status": log_row.status,
        "id": log_row.id,
        "alert_type": alert_type,
        "severity": severity,
        "title": title,
        "recipients": recipients,
        "provider_used": log_row.provider_used,
        "error_message": log_row.error_message,
    }


def _query_prometheus_scalar(promql: str) -> Optional[float]:
    prom_url = (settings.PROMETHEUS_URL or "").rstrip("/")
    if not prom_url or settings.ENVIRONMENT == "test":
        return None
    try:
        import requests

        resp = requests.get(f"{prom_url}/api/v1/query", params={"query": promql}, timeout=2)
        if not resp.ok:
            return None
        result = resp.json().get("data", {}).get("result", [])
        if not result:
            return None
        return float(result[0]["value"][1])
    except Exception:
        return None


def evaluate_and_dispatch_critical_alerts(
    db: Session,
    *,
    now_utc: Optional[datetime] = None,
    cooldown_minutes: int = 30,
) -> List[Dict[str, Any]]:
    """Evaluate all Section 13 critical health & security conditions and fire immediate alerts."""
    ref_utc = now_utc or datetime.now(timezone.utc)
    if ref_utc.tzinfo is None:
        ref_utc = ref_utc.replace(tzinfo=timezone.utc)

    dispatched: List[Dict[str, Any]] = []

    def _fire(alert_type: str, severity: str, title: str, summary: str, snapshot: Dict[str, Any]):
        res = dispatch_immediate_critical_alert(
            db,
            alert_type=alert_type,
            severity=severity,
            title=title,
            summary=summary,
            metric_snapshot=snapshot,
            cooldown_minutes=cooldown_minutes,
            now_utc=ref_utc,
        )
        dispatched.append(res)

    # 1. API Downtime & Critical 5xx Server Errors (Prometheus)
    api_up = _query_prometheus_scalar('min(up{job="suqafuran-backend"})')
    if api_up is not None and api_up < 1.0:
        _fire(
            "api_downtime",
            "critical",
            "Suqafuran Backend API Unreachable",
            "Prometheus reports suqafuran-backend target is DOWN (up == 0). Immediate intervention required.",
            {"prometheus_up": api_up},
        )

    err_5xx = _query_prometheus_scalar('sum(increase(http_requests_total{status=~"5.."}[10m]))')
    if err_5xx is not None and err_5xx >= 10.0:
        _fire(
            "critical_server_errors",
            "critical",
            f"Critical 5xx Server Error Spike ({int(round(err_5xx))} in 10m)",
            "Elevated HTTP 5xx server error rate detected on Suqafuran API in the last 10 minutes.",
            {"http_5xx_last_10m": int(round(err_5xx))},
        )

    # 2. OTP Delivery Failures (>= 5 in last 15m)
    since_15m = ref_utc - timedelta(minutes=15)
    otp_fail_row = db.execute(
        text(
            """
            SELECT COUNT(*) AS cnt
            FROM analytics_otp_event
            WHERE is_test = FALSE AND event_name = 'otp_delivery_failed' AND occurred_at >= :s
            """
        ),
        {"s": since_15m},
    ).mappings().first()
    otp_delivery_fails = int(otp_fail_row["cnt"] or 0) if otp_fail_row else 0
    if otp_delivery_fails >= 5:
        _fire(
            "otp_delivery_failures",
            "critical",
            f"OTP Delivery Failure Spike ({otp_delivery_fails} in 15m)",
            f"{otp_delivery_fails} verification code deliveries failed in the last 15 minutes. Check SMS/Resend providers immediately.",
            {"otp_delivery_failures_15m": otp_delivery_fails, "threshold": 5},
        )

    # 3. Email Delivery Problems (>= 5 bounced/failed in last 30m)
    since_30m = ref_utc - timedelta(minutes=30)
    email_fail_row = db.execute(
        text(
            """
            SELECT
                SUM(CASE WHEN event_type = 'bounced' THEN 1 ELSE 0 END) AS bounced,
                SUM(CASE WHEN event_type = 'failed' THEN 1 ELSE 0 END) AS failed
            FROM analytics_email_event
            WHERE is_test = FALSE AND event_type IN ('bounced', 'failed') AND occurred_at >= :s
            """
        ),
        {"s": since_30m},
    ).mappings().first()
    bounced_30m = int(email_fail_row["bounced"] or 0) if email_fail_row else 0
    failed_30m = int(email_fail_row["failed"] or 0) if email_fail_row else 0
    if (bounced_30m + failed_30m) >= 5:
        _fire(
            "email_delivery_problems",
            "critical",
            f"Email Delivery Problems ({bounced_30m + failed_30m} failures/bounces in 30m)",
            "Resend/SMTP email delivery errors or bounces exceeded threshold in the last 30 minutes.",
            {"bounced_30m": bounced_30m, "failed_30m": failed_30m, "threshold": 5},
        )

    # 4. Suspicious Authentication / Password Reset Activity (30m)
    susp_row = db.execute(
        text(
            """
            SELECT COUNT(*) AS flagged_accounts, COALESCE(MAX(attempts), 0) AS max_attempts
            FROM (
                SELECT identifier_hash, COUNT(*) AS attempts
                FROM analytics_otp_event
                WHERE is_test = FALSE
                  AND event_name IN ('password_reset_requested', 'password_reset_failed', 'otp_verification_failed')
                  AND occurred_at >= :s
                GROUP BY identifier_hash
                HAVING COUNT(*) >= 5
            ) sub
            """
        ),
        {"s": since_30m},
    ).mappings().first()
    flagged_accts = int(susp_row["flagged_accounts"] or 0) if susp_row else 0
    if flagged_accts >= 1:
        _fire(
            "suspicious_auth_activity",
            "critical",
            f"Suspicious Authentication Activity ({flagged_accts} account(s) flagged)",
            "High-frequency password reset or failed OTP verification attempts detected against hashed account identifier(s).",
            {
                "flagged_hashed_identifiers": flagged_accts,
                "max_attempts_30m": int(susp_row["max_attempts"] or 0),
                "window_minutes": 30,
            },
        )

    # 5. Unusual Registration Failures (30m)
    reg_row = db.execute(
        text(
            """
            SELECT
                SUM(CASE WHEN event_name = 'signup_started' THEN 1 ELSE 0 END) AS started,
                SUM(CASE WHEN event_name = 'signup_completed' THEN 1 ELSE 0 END) AS completed
            FROM visitor_analytics_event
            WHERE is_test = FALSE AND occurred_at >= :s
              AND event_name IN ('signup_started', 'signup_completed')
            """
        ),
        {"s": since_30m},
    ).mappings().first()
    reg_started = int(reg_row["started"] or 0) if reg_row else 0
    reg_completed = int(reg_row["completed"] or 0) if reg_row else 0
    if reg_started >= 8 and (reg_completed / max(reg_started, 1)) < 0.25:
        _fire(
            "unusual_registration_failures",
            "warning",
            f"Unusual Registration Drop-Off ({reg_completed}/{reg_started} completed in 30m)",
            "Registration completion fell below 25% across active signup attempts in the last 30 minutes.",
            {"signups_started_30m": reg_started, "signups_completed_30m": reg_completed},
        )

    # 6. Sudden Traffic Drop (> 70% drop vs previous hour when baseline >= 20 sessions)
    since_1h = ref_utc - timedelta(hours=1)
    since_2h = ref_utc - timedelta(hours=2)
    traffic_row = db.execute(
        text(
            """
            SELECT
                SUM(CASE WHEN started_at >= :h1 AND started_at < :now THEN 1 ELSE 0 END) AS curr_hour,
                SUM(CASE WHEN started_at >= :h2 AND started_at < :h1 THEN 1 ELSE 0 END) AS prev_hour
            FROM analytics_session
            WHERE is_test = FALSE AND started_at >= :h2 AND started_at < :now
            """
        ),
        {"h2": since_2h, "h1": since_1h, "now": ref_utc},
    ).mappings().first()
    curr_h = int(traffic_row["curr_hour"] or 0) if traffic_row else 0
    prev_h = int(traffic_row["prev_hour"] or 0) if traffic_row else 0
    if prev_h >= 20 and curr_h <= int(prev_h * 0.30):
        drop_pct = round(((prev_h - curr_h) / prev_h) * 100.0, 1)
        _fire(
            "sudden_traffic_drop",
            "warning",
            f"Sudden Traffic Drop (-{drop_pct}% Hour-over-Hour)",
            f"Visitor sessions dropped from {prev_h} in the prior hour to {curr_h} in the last hour. Check Cloudflare, Nginx, and frontend availability.",
            {"current_hour_sessions": curr_h, "previous_hour_sessions": prev_h, "drop_pct": drop_pct},
        )

    # 7. Database Pool Saturation & Redis Failure
    if _dialect_supports_concat(db):
        try:
            conn_row = db.execute(
                text(
                    "SELECT COUNT(*) AS active_conns FROM pg_stat_activity WHERE datname = current_database()"
                )
            ).mappings().first()
            active_conns = int(conn_row["active_conns"] or 0) if conn_row else 0
            if active_conns >= 21:
                _fire(
                    "database_pool_saturation",
                    "critical",
                    f"PostgreSQL Connection Saturation ({active_conns}/25)",
                    "Managed PostgreSQL active connections are nearing the 25-connection hard limit.",
                    {"active_connections": active_conns, "max_connections": 25},
                )
        except Exception as e:
            db.rollback()
            _fire(
                "database_failure",
                "critical",
                "PostgreSQL Health Query Failed",
                f"Database health probe raised an exception: {str(e)[:200]}",
                {"error": str(e)[:200]},
            )

    if settings.ENVIRONMENT != "test":
        try:
            r = session_manager._ensure_redis()
            if r is None:
                raise RuntimeError("Redis client unavailable")
            r.ping()
        except Exception as e:
            _fire(
                "redis_failure",
                "critical",
                "Redis Connectivity Failure",
                f"Suqafuran live analytics & Celery broker Redis probe failed: {str(e)[:200]}",
                {"error": str(e)[:200]},
            )

    # 8. Excessive Background Task Failures (Prometheus + Failed Report Dispatches)
    celery_fails = _query_prometheus_scalar("sum(increase(celery_task_failures_total[15m]))")
    if celery_fails is not None and celery_fails >= 5.0:
        _fire(
            "excessive_celery_failures",
            "critical",
            f"Excessive Background Task Failures ({int(round(celery_fails))} in 15m)",
            "Celery worker recorded elevated task failures over the last 15 minutes.",
            {"celery_failures_15m": int(round(celery_fails))},
        )

    return dispatched
