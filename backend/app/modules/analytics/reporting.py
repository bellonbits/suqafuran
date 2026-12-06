"""Suqafuran Automated Scheduled Intelligence Reports (Africa/Nairobi EAT).

Generates and dispatches Morning (07:00 EAT), Midday (12:00 EAT), and Evening (17:00 EAT)
executive HTML intelligence emails backed 100% by live production PostgreSQL, Redis,
and Prometheus telemetry.

Security & Integrity Invariants:
- NEVER includes OTP codes, passwords, password reset tokens, or private message bodies.
- NEVER fabricates missing analytics data; displays real counts and explicitly labels
  incomplete / partial reporting periods.
- Prevents duplicate scheduled dispatches per (report_type, Africa/Nairobi date).
- Uses Resend primary delivery with automatic SMTP fallback and configurable CC recipients.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape
import logging
import time
from typing import Any, Dict, List, Optional, Tuple
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlmodel import Session, select

from app.core.config import settings
from app.modules.analytics.communications import record_email_event
from app.modules.analytics.models import (
    AnalyticsCriticalAlertLog,
    AnalyticsReportHistory,
    AnalyticsReportSchedule,
)
from app.modules.analytics.session_manager import session_manager
from app.services.email_strategies import email_dispatcher

logger = logging.getLogger(__name__)

EAT_TZ_NAME = "Africa/Nairobi"
EAT_TZ = ZoneInfo(EAT_TZ_NAME)

DEFAULT_SCHEDULES: List[Dict[str, Any]] = [
    {
        "report_type": "morning",
        "title": "Morning Intelligence Report",
        "schedule_hour_eat": 7,
        "schedule_minute_eat": 0,
    },
    {
        "report_type": "midday",
        "title": "Midday Intelligence Report",
        "schedule_hour_eat": 12,
        "schedule_minute_eat": 0,
    },
    {
        "report_type": "evening",
        "title": "Evening Intelligence Report",
        "schedule_hour_eat": 17,
        "schedule_minute_eat": 0,
    },
]

VALID_REPORT_TYPES = {"morning", "midday", "evening"}


def _parse_email_list(raw: Any) -> List[str]:
    if not raw:
        return []
    if isinstance(raw, str):
        items = [x.strip() for x in raw.split(",") if x.strip()]
    elif isinstance(raw, list):
        items = [str(x).strip() for x in raw if str(x).strip()]
    else:
        return []
    seen = set()
    out: List[str] = []
    for email in items:
        low = email.lower()
        if "@" in low and low not in seen:
            seen.add(low)
            out.append(email)
    return out


def _default_recipients() -> List[str]:
    recips = _parse_email_list(settings.REPORT_DEFAULT_RECIPIENT)
    return recips or ["petergatitu61@gmail.com"]


def _default_cc() -> List[str]:
    return _parse_email_list(settings.REPORT_DEFAULT_CC)


def ensure_default_schedules(db: Session) -> List[AnalyticsReportSchedule]:
    """Idempotently ensure report/alert tables & morning/midday/evening EAT schedules exist."""
    bind = db.get_bind()
    if bind is not None:
        AnalyticsReportSchedule.metadata.create_all(
            bind,
            tables=[
                AnalyticsReportSchedule.__table__,
                AnalyticsReportHistory.__table__,
                AnalyticsCriticalAlertLog.__table__,
            ],
            checkfirst=True,
        )
    existing = {
        row.report_type: row
        for row in db.exec(select(AnalyticsReportSchedule)).all()
    }
    created = False
    for spec in DEFAULT_SCHEDULES:
        if spec["report_type"] not in existing:
            sched = AnalyticsReportSchedule(
                report_type=spec["report_type"],
                title=spec["title"],
                enabled=True,
                schedule_hour_eat=spec["schedule_hour_eat"],
                schedule_minute_eat=spec["schedule_minute_eat"],
                timezone_name=EAT_TZ_NAME,
                recipients=_default_recipients(),
                cc_recipients=_default_cc(),
                include_registered_names=True,
                grafana_base_url=(settings.GRAFANA_PUBLIC_URL or "https://monitor.suqafuran.com").rstrip("/"),
            )
            db.add(sched)
            existing[spec["report_type"]] = sched
            created = True
    if created:
        db.commit()
    return [existing[s["report_type"]] for s in DEFAULT_SCHEDULES]


def compute_report_window(
    report_type: str,
    now_utc: Optional[datetime] = None,
    tz_name: str = EAT_TZ_NAME,
) -> Dict[str, Any]:
    """Compute timezone-aware Africa/Nairobi reporting period bounds and metadata."""
    rt = report_type.strip().lower()
    if rt not in VALID_REPORT_TYPES:
        raise ValueError(f"Unsupported report_type: {report_type}")

    tz = ZoneInfo(tz_name or EAT_TZ_NAME)
    ref_utc = now_utc or datetime.now(timezone.utc)
    if ref_utc.tzinfo is None:
        ref_utc = ref_utc.replace(tzinfo=timezone.utc)
    now_local = ref_utc.astimezone(tz)

    today_start_local = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    yesterday_start_local = today_start_local - timedelta(days=1)

    overnight_start_local: Optional[datetime] = None
    overnight_end_local: Optional[datetime] = None
    comparison_start_local: Optional[datetime] = None
    comparison_end_local: Optional[datetime] = None

    if rt == "morning":
        period_start_local = yesterday_start_local
        period_end_local = today_start_local
        is_partial = False
        period_label = (
            f"Previous Full Day ({yesterday_start_local.strftime('%a, %d %b %Y')}, "
            f"00:00–24:00 EAT) + Overnight Activity"
        )
        overnight_start_local = yesterday_start_local + timedelta(hours=22)
        overnight_end_local = now_local
        comparison_start_local = yesterday_start_local - timedelta(days=1)
        comparison_end_local = yesterday_start_local
    elif rt == "midday":
        morning_cutoff = today_start_local + timedelta(hours=7)
        if now_local >= morning_cutoff:
            period_start_local = morning_cutoff
            period_label = (
                f"Since Morning Report (07:00–{now_local.strftime('%H:%M')} EAT, "
                f"{now_local.strftime('%a, %d %b %Y')}) — Partial Day"
            )
        else:
            period_start_local = today_start_local
            period_label = (
                f"Today So Far (00:00–{now_local.strftime('%H:%M')} EAT, "
                f"{now_local.strftime('%a, %d %b %Y')}) — Partial Day"
            )
        period_end_local = now_local
        is_partial = True
    else:  # evening
        period_start_local = today_start_local
        period_end_local = now_local
        is_partial = not (now_local.hour == 23 and now_local.minute >= 55)
        partial_suffix = " — Day Still In Progress" if is_partial else " — Full Day Complete"
        period_label = (
            f"Full-Day Performance ({today_start_local.strftime('%a, %d %b %Y')}, "
            f"00:00–{now_local.strftime('%H:%M')} EAT){partial_suffix}"
        )
        # Compare against same elapsed duration yesterday (or full yesterday if late evening)
        elapsed = period_end_local - period_start_local
        comparison_start_local = yesterday_start_local
        comparison_end_local = yesterday_start_local + max(elapsed, timedelta(hours=1))

    return {
        "report_type": rt,
        "timezone_name": tz_name or EAT_TZ_NAME,
        "report_date_eat": now_local.date().isoformat(),
        "generated_at_eat": now_local.strftime("%a, %d %b %Y %H:%M EAT"),
        "period_label": period_label,
        "is_partial_period": is_partial,
        "period_start_utc": period_start_local.astimezone(timezone.utc),
        "period_end_utc": period_end_local.astimezone(timezone.utc),
        "overnight_start_utc": overnight_start_local.astimezone(timezone.utc) if overnight_start_local else None,
        "overnight_end_utc": overnight_end_local.astimezone(timezone.utc) if overnight_end_local else None,
        "comparison_start_utc": comparison_start_local.astimezone(timezone.utc) if comparison_start_local else None,
        "comparison_end_utc": comparison_end_local.astimezone(timezone.utc) if comparison_end_local else None,
    }


def _pct(num: float, den: float) -> float:
    if not den:
        return 0.0
    return round((float(num) / float(den)) * 100.0, 1)


def _delta_pct(curr: float, prev: float) -> Optional[float]:
    if prev == 0:
        return None if curr == 0 else 100.0
    return round(((float(curr) - float(prev)) / float(prev)) * 100.0, 1)


def _query_visitor_summary(db: Session, start_utc: datetime, end_utc: datetime) -> Dict[str, Any]:
    row = db.execute(
        text(
            """
            SELECT
                COUNT(*) AS total_sessions,
                COUNT(DISTINCT anonymous_id) AS unique_visitors,
                SUM(CASE WHEN is_returning = FALSE THEN 1 ELSE 0 END) AS new_sessions,
                SUM(CASE WHEN is_returning = TRUE THEN 1 ELSE 0 END) AS returning_sessions,
                COUNT(DISTINCT CASE WHEN is_registered = TRUE THEN COALESCE(CAST(user_id AS TEXT), anonymous_id) END) AS registered_visitors,
                COUNT(DISTINCT CASE WHEN is_registered = FALSE THEN anonymous_id END) AS anonymous_visitors,
                COALESCE(SUM(page_views), 0) AS page_views,
                COALESCE(AVG(duration_seconds), 0) AS avg_duration_seconds
            FROM analytics_session
            WHERE is_test = FALSE AND started_at >= :s AND started_at < :e
            """
        ),
        {"s": start_utc, "e": end_utc},
    ).mappings().first()

    platforms = db.execute(
        text(
            """
            SELECT platform, COUNT(*) AS sessions, COUNT(DISTINCT anonymous_id) AS visitors
            FROM analytics_session
            WHERE is_test = FALSE AND started_at >= :s AND started_at < :e
            GROUP BY platform
            ORDER BY sessions DESC
            """
        ),
        {"s": start_utc, "e": end_utc},
    ).mappings().all()

    return {
        "total_sessions": int(row["total_sessions"] or 0) if row else 0,
        "unique_visitors": int(row["unique_visitors"] or 0) if row else 0,
        "new_visitors": int(row["new_sessions"] or 0) if row else 0,
        "returning_visitors": int(row["returning_sessions"] or 0) if row else 0,
        "registered_visitors": int(row["registered_visitors"] or 0) if row else 0,
        "anonymous_visitors": int(row["anonymous_visitors"] or 0) if row else 0,
        "page_views": int(row["page_views"] or 0) if row else 0,
        "avg_duration_seconds": round(float(row["avg_duration_seconds"] or 0.0), 1) if row else 0.0,
        "by_platform": [
            {
                "platform": str(r["platform"] or "unknown"),
                "sessions": int(r["sessions"] or 0),
                "visitors": int(r["visitors"] or 0),
            }
            for r in platforms
        ],
    }


def _query_top_cities(db: Session, start_utc: datetime, end_utc: datetime, limit: int = 8) -> List[Dict[str, Any]]:
    rows = db.execute(
        text(
            """
            SELECT
                COALESCE(NULLIF(TRIM(city), ''), 'Unknown City') AS city,
                COALESCE(NULLIF(TRIM(country), ''), 'Unknown') AS country,
                COUNT(*) AS sessions,
                COUNT(DISTINCT anonymous_id) AS visitors,
                SUM(CASE WHEN is_registered = TRUE THEN 1 ELSE 0 END) AS registered_sessions,
                COALESCE(SUM(searches_count), 0) AS searches
            FROM analytics_session
            WHERE is_test = FALSE AND started_at >= :s AND started_at < :e
            GROUP BY COALESCE(NULLIF(TRIM(city), ''), 'Unknown City'),
                     COALESCE(NULLIF(TRIM(country), ''), 'Unknown')
            ORDER BY sessions DESC
            LIMIT :lim
            """
        ),
        {"s": start_utc, "e": end_utc, "lim": limit},
    ).mappings().all()
    total_sessions = sum(int(r["sessions"] or 0) for r in rows) or 1
    return [
        {
            "city": str(r["city"]),
            "country": str(r["country"]),
            "sessions": int(r["sessions"] or 0),
            "visitors": int(r["visitors"] or 0),
            "registered_sessions": int(r["registered_sessions"] or 0),
            "searches": int(r["searches"] or 0),
            "share_pct": _pct(int(r["sessions"] or 0), total_sessions),
        }
        for r in rows
    ]


def _query_search_intelligence(db: Session, start_utc: datetime, end_utc: datetime) -> Dict[str, Any]:
    totals = db.execute(
        text(
            """
            SELECT
                COUNT(*) AS total_searches,
                SUM(CASE WHEN is_zero_result = TRUE THEN 1 ELSE 0 END) AS zero_result_searches,
                SUM(CASE WHEN clicked_result = TRUE THEN 1 ELSE 0 END) AS clicked_searches,
                SUM(CASE WHEN contacted_seller = TRUE THEN 1 ELSE 0 END) AS contacted_searches
            FROM analytics_search_log
            WHERE is_test = FALSE AND searched_at >= :s AND searched_at < :e
            """
        ),
        {"s": start_utc, "e": end_utc},
    ).mappings().first()

    popular = db.execute(
        text(
            """
            SELECT
                query_normalized AS query,
                COUNT(*) AS searches,
                ROUND(AVG(results_count), 1) AS avg_results,
                SUM(CASE WHEN is_zero_result = TRUE THEN 1 ELSE 0 END) AS zero_hits
            FROM analytics_search_log
            WHERE is_test = FALSE AND searched_at >= :s AND searched_at < :e
            GROUP BY query_normalized
            ORDER BY searches DESC
            LIMIT 8
            """
        ),
        {"s": start_utc, "e": end_utc},
    ).mappings().all()

    zero_results = db.execute(
        text(
            """
            SELECT
                query_normalized AS query,
                COUNT(*) AS searches,
                MAX(COALESCE(NULLIF(TRIM(city), ''), country)) AS top_location
            FROM analytics_search_log
            WHERE is_test = FALSE AND is_zero_result = TRUE
              AND searched_at >= :s AND searched_at < :e
            GROUP BY query_normalized
            ORDER BY searches DESC
            LIMIT 8
            """
        ),
        {"s": start_utc, "e": end_utc},
    ).mappings().all()

    total_s = int(totals["total_searches"] or 0) if totals else 0
    zero_s = int(totals["zero_result_searches"] or 0) if totals else 0
    clicked_s = int(totals["clicked_searches"] or 0) if totals else 0

    return {
        "total_searches": total_s,
        "zero_result_searches": zero_s,
        "zero_result_rate_pct": _pct(zero_s, total_s),
        "click_through_rate_pct": _pct(clicked_s, total_s),
        "popular_terms": [
            {
                "query": str(r["query"]),
                "searches": int(r["searches"] or 0),
                "avg_results": float(r["avg_results"] or 0.0),
                "zero_hits": int(r["zero_hits"] or 0),
            }
            for r in popular
        ],
        "zero_result_terms": [
            {
                "query": str(r["query"]),
                "searches": int(r["searches"] or 0),
                "top_location": str(r["top_location"] or "Unknown"),
            }
            for r in zero_results
        ],
    }


def _query_funnel_and_registrations(
    db: Session, start_utc: datetime, end_utc: datetime, total_sessions: int
) -> Dict[str, Any]:
    event_counts = {
        str(r["event_name"]): int(r["sessions"] or 0)
        for r in db.execute(
            text(
                """
                SELECT event_name, COUNT(DISTINCT session_id) AS sessions
                FROM visitor_analytics_event
                WHERE is_test = FALSE AND occurred_at >= :s AND occurred_at < :e
                  AND event_name IN (
                      'search_performed', 'product_viewed', 'signup_started',
                      'signup_completed', 'login_completed', 'contact_seller_clicked',
                      'listing_published', 'frontend_error'
                  )
                GROUP BY event_name
                """
            ),
            {"s": start_utc, "e": end_utc},
        ).mappings().all()
    }

    # Authoritative user registration counts from the "user" table
    user_row = None
    try:
        # User.created_at is stored as naive UTC timestamp in PostgreSQL
        s_naive = start_utc.replace(tzinfo=None)
        e_naive = end_utc.replace(tzinfo=None)
        user_row = db.execute(
            text(
                """
                SELECT
                    COUNT(*) AS new_users,
                    SUM(CASE WHEN u.is_verified = TRUE OR u.email_verified = TRUE THEN 1 ELSE 0 END) AS verified_users,
                    SUM(
                        CASE WHEN u.is_agent = TRUE
                                  OR (u.business_name IS NOT NULL AND TRIM(u.business_name) <> '')
                                  OR EXISTS (SELECT 1 FROM listing l WHERE l.owner_id = u.id)
                             THEN 1 ELSE 0 END
                    ) AS seller_signups
                FROM "user" u
                WHERE u.created_at >= :s AND u.created_at < :e
                """
            ),
            {"s": s_naive, "e": e_naive},
        ).mappings().first()
    except Exception as e:
        logger.warning(f"[IntelligenceReport] User registration query fallback: {e}")
        db.rollback()
        user_row = None

    new_users = int(user_row["new_users"] or 0) if user_row else event_counts.get("signup_completed", 0)
    verified_users = int(user_row["verified_users"] or 0) if user_row else 0
    seller_signups = int(user_row["seller_signups"] or 0) if user_row else 0
    buyer_signups = max(new_users - seller_signups, 0)

    signups_started = max(event_counts.get("signup_started", 0), new_users)
    signups_completed = max(event_counts.get("signup_completed", 0), new_users)
    product_viewers = event_counts.get("product_viewed", 0)
    searchers = event_counts.get("search_performed", 0)
    seller_contacts = event_counts.get("contact_seller_clicked", 0)
    listings_published = event_counts.get("listing_published", 0)

    return {
        "new_registrations": new_users,
        "verified_registrations": verified_users,
        "buyer_signups": buyer_signups,
        "seller_signups": seller_signups,
        "signups_started": signups_started,
        "signups_completed": signups_completed,
        "registration_conversion_pct": _pct(signups_completed, total_sessions),
        "signup_completion_pct": _pct(signups_completed, signups_started),
        "seller_share_pct": _pct(seller_signups, new_users),
        "buyer_conversion_pct": _pct(seller_contacts, max(product_viewers, 1)) if product_viewers else 0.0,
        "listings_published": listings_published,
        "seller_contacts": seller_contacts,
        "frontend_errors": event_counts.get("frontend_error", 0),
        "funnel_stages": [
            {"label": "Total Sessions", "count": total_sessions, "pct": 100.0 if total_sessions else 0.0},
            {"label": "Searched Marketplace", "count": searchers, "pct": _pct(searchers, total_sessions)},
            {"label": "Viewed Products", "count": product_viewers, "pct": _pct(product_viewers, total_sessions)},
            {"label": "Contacted Seller", "count": seller_contacts, "pct": _pct(seller_contacts, total_sessions)},
            {"label": "Started Signup", "count": signups_started, "pct": _pct(signups_started, total_sessions)},
            {"label": "Completed Signup", "count": signups_completed, "pct": _pct(signups_completed, total_sessions)},
        ],
    }


def _query_products_categories_sellers(db: Session, start_utc: datetime, end_utc: datetime) -> Dict[str, Any]:
    top_categories = db.execute(
        text(
            """
            SELECT
                COALESCE(NULLIF(TRIM(category_name), ''), 'Uncategorized') AS category,
                COUNT(*) AS events,
                COUNT(DISTINCT session_id) AS sessions
            FROM visitor_analytics_event
            WHERE is_test = FALSE AND occurred_at >= :s AND occurred_at < :e
              AND category_name IS NOT NULL AND TRIM(category_name) <> ''
              AND event_name IN ('product_viewed', 'category_viewed', 'contact_seller_clicked')
            GROUP BY COALESCE(NULLIF(TRIM(category_name), ''), 'Uncategorized')
            ORDER BY events DESC
            LIMIT 6
            """
        ),
        {"s": start_utc, "e": end_utc},
    ).mappings().all()

    top_products_rows = db.execute(
        text(
            """
            SELECT
                e.listing_id,
                COALESCE(MAX(l.title_en), MAX(l.title_so), CONCAT('Listing #', CAST(e.listing_id AS TEXT))) AS title,
                MAX(COALESCE(e.category_name, 'General')) AS category,
                SUM(CASE WHEN e.event_name = 'product_viewed' THEN 1 ELSE 0 END) AS views,
                SUM(CASE WHEN e.event_name = 'contact_seller_clicked' THEN 1 ELSE 0 END) AS contacts
            FROM visitor_analytics_event e
            LEFT JOIN listing l ON l.id = e.listing_id
            WHERE e.is_test = FALSE AND e.occurred_at >= :s AND e.occurred_at < :e
              AND e.listing_id IS NOT NULL
              AND e.event_name IN ('product_viewed', 'contact_seller_clicked')
            GROUP BY e.listing_id
            ORDER BY views DESC, contacts DESC
            LIMIT 6
            """
        ),
        {"s": start_utc, "e": end_utc},
    ).mappings().all() if _dialect_supports_concat(db) else db.execute(
        text(
            """
            SELECT
                e.listing_id,
                COALESCE(MAX(l.title_en), MAX(l.title_so), 'Listing #' || CAST(e.listing_id AS TEXT)) AS title,
                MAX(COALESCE(e.category_name, 'General')) AS category,
                SUM(CASE WHEN e.event_name = 'product_viewed' THEN 1 ELSE 0 END) AS views,
                SUM(CASE WHEN e.event_name = 'contact_seller_clicked' THEN 1 ELSE 0 END) AS contacts
            FROM visitor_analytics_event e
            LEFT JOIN listing l ON l.id = e.listing_id
            WHERE e.is_test = FALSE AND e.occurred_at >= :s AND e.occurred_at < :e
              AND e.listing_id IS NOT NULL
              AND e.event_name IN ('product_viewed', 'contact_seller_clicked')
            GROUP BY e.listing_id
            ORDER BY views DESC, contacts DESC
            LIMIT 6
            """
        ),
        {"s": start_utc, "e": end_utc},
    ).mappings().all()

    top_sellers_rows = []
    try:
        top_sellers_rows = db.execute(
            text(
                """
                SELECT
                    l.owner_id AS seller_id,
                    COALESCE(MAX(u.full_name), 'Seller') AS seller_name,
                    SUM(CASE WHEN e.event_name = 'product_viewed' THEN 1 ELSE 0 END) AS listing_views,
                    SUM(CASE WHEN e.event_name = 'contact_seller_clicked' THEN 1 ELSE 0 END) AS buyer_contacts,
                    COUNT(DISTINCT e.listing_id) AS active_listings
                FROM visitor_analytics_event e
                JOIN listing l ON l.id = e.listing_id
                LEFT JOIN "user" u ON u.id = l.owner_id
                WHERE e.is_test = FALSE AND e.occurred_at >= :s AND e.occurred_at < :e
                  AND e.listing_id IS NOT NULL
                  AND e.event_name IN ('product_viewed', 'contact_seller_clicked')
                GROUP BY l.owner_id
                ORDER BY buyer_contacts DESC, listing_views DESC
                LIMIT 5
                """
            ),
            {"s": start_utc, "e": end_utc},
        ).mappings().all()
    except Exception as e:
        logger.warning(f"[IntelligenceReport] Top sellers query fallback: {e}")
        db.rollback()
        top_sellers_rows = []

    return {
        "top_categories": [
            {
                "category": str(r["category"]),
                "events": int(r["events"] or 0),
                "sessions": int(r["sessions"] or 0),
            }
            for r in top_categories
        ],
        "top_products": [
            {
                "listing_id": int(r["listing_id"]),
                "title": str(r["title"] or f"Listing #{r['listing_id']}")[:64],
                "category": str(r["category"] or "General"),
                "views": int(r["views"] or 0),
                "contacts": int(r["contacts"] or 0),
            }
            for r in top_products_rows
        ],
        "top_sellers": [
            {
                "seller_id": int(r["seller_id"]),
                "seller_name": str(r["seller_name"] or f"Seller #{r['seller_id']}"),
                "listing_views": int(r["listing_views"] or 0),
                "buyer_contacts": int(r["buyer_contacts"] or 0),
                "active_listings": int(r["active_listings"] or 0),
            }
            for r in top_sellers_rows
        ],
    }


def _dialect_supports_concat(db: Session) -> bool:
    try:
        return db.bind is not None and db.bind.dialect.name != "sqlite"
    except Exception:
        return True


def _query_otp_and_password_reset(db: Session, start_utc: datetime, end_utc: datetime) -> Dict[str, Any]:
    otp_row = db.execute(
        text(
            """
            SELECT
                SUM(CASE WHEN event_name = 'otp_requested' THEN 1 ELSE 0 END) AS requested,
                SUM(CASE WHEN event_name = 'otp_dispatch_succeeded' THEN 1 ELSE 0 END) AS dispatched,
                SUM(CASE WHEN event_name = 'otp_delivery_confirmed' THEN 1 ELSE 0 END) AS delivered,
                SUM(CASE WHEN event_name = 'otp_delivery_failed' THEN 1 ELSE 0 END) AS delivery_failed,
                SUM(CASE WHEN event_name = 'otp_verification_succeeded' THEN 1 ELSE 0 END) AS verified,
                SUM(CASE WHEN event_name = 'otp_verification_failed' THEN 1 ELSE 0 END) AS verify_failed,
                SUM(CASE WHEN event_name = 'otp_expired' THEN 1 ELSE 0 END) AS expired,
                SUM(CASE WHEN event_name = 'otp_resent' THEN 1 ELSE 0 END) AS resent,
                AVG(CASE WHEN event_name = 'otp_verification_succeeded' THEN latency_seconds END) AS avg_latency_s
            FROM analytics_otp_event
            WHERE is_test = FALSE AND occurred_at >= :s AND occurred_at < :e
            """
        ),
        {"s": start_utc, "e": end_utc},
    ).mappings().first()

    reset_row = db.execute(
        text(
            """
            SELECT
                SUM(CASE WHEN event_name = 'password_reset_requested' THEN 1 ELSE 0 END) AS reset_requested,
                SUM(CASE WHEN event_name = 'password_reset_email_sent' THEN 1 ELSE 0 END) AS reset_sent,
                SUM(CASE WHEN event_name = 'password_reset_email_delivered' THEN 1 ELSE 0 END) AS reset_delivered,
                SUM(CASE WHEN event_name = 'password_reset_email_failed' THEN 1 ELSE 0 END) AS reset_delivery_failed,
                SUM(CASE WHEN event_name = 'password_reset_completed' THEN 1 ELSE 0 END) AS reset_completed,
                SUM(CASE WHEN event_name = 'password_reset_failed' THEN 1 ELSE 0 END) AS reset_failed
            FROM analytics_otp_event
            WHERE is_test = FALSE AND purpose = 'password_reset'
              AND occurred_at >= :s AND occurred_at < :e
            """
        ),
        {"s": start_utc, "e": end_utc},
    ).mappings().first()

    suspicious_rows = db.execute(
        text(
            """
            SELECT identifier_hash, COUNT(*) AS attempts
            FROM analytics_otp_event
            WHERE is_test = FALSE AND purpose = 'password_reset'
              AND event_name IN ('password_reset_requested', 'password_reset_failed')
              AND occurred_at >= :s AND occurred_at < :e
            GROUP BY identifier_hash
            HAVING COUNT(*) >= 3
            """
        ),
        {"s": start_utc, "e": end_utc},
    ).mappings().all()

    requested = int(otp_row["requested"] or 0) if otp_row else 0
    verified = int(otp_row["verified"] or 0) if otp_row else 0
    reset_req = int(reset_row["reset_requested"] or 0) if reset_row else 0
    reset_done = int(reset_row["reset_completed"] or 0) if reset_row else 0

    return {
        "otp_requested": requested,
        "otp_dispatched": int(otp_row["dispatched"] or 0) if otp_row else 0,
        "otp_delivered": int(otp_row["delivered"] or 0) if otp_row else 0,
        "otp_delivery_failed": int(otp_row["delivery_failed"] or 0) if otp_row else 0,
        "otp_verified": verified,
        "otp_verify_failed": int(otp_row["verify_failed"] or 0) if otp_row else 0,
        "otp_expired": int(otp_row["expired"] or 0) if otp_row else 0,
        "otp_resent": int(otp_row["resent"] or 0) if otp_row else 0,
        "otp_conversion_pct": _pct(verified, requested),
        "otp_avg_latency_s": round(float(otp_row["avg_latency_s"] or 0.0), 1) if otp_row else 0.0,
        "reset_requested": reset_req,
        "reset_sent": int(reset_row["reset_sent"] or 0) if reset_row else 0,
        "reset_delivered": int(reset_row["reset_delivered"] or 0) if reset_row else 0,
        "reset_delivery_failed": int(reset_row["reset_delivery_failed"] or 0) if reset_row else 0,
        "reset_completed": reset_done,
        "reset_failed": int(reset_row["reset_failed"] or 0) if reset_row else 0,
        "reset_success_pct": _pct(reset_done, reset_req),
        "suspicious_reset_accounts": len(suspicious_rows),
    }


def _query_email_performance(db: Session, start_utc: datetime, end_utc: datetime) -> Dict[str, Any]:
    rows = db.execute(
        text(
            """
            SELECT
                email_scope,
                SUM(CASE WHEN event_type = 'sent' THEN 1 ELSE 0 END) AS sent,
                SUM(CASE WHEN event_type = 'delivered' THEN 1 ELSE 0 END) AS delivered,
                SUM(CASE WHEN event_type = 'bounced' THEN 1 ELSE 0 END) AS bounced,
                SUM(CASE WHEN event_type = 'failed' THEN 1 ELSE 0 END) AS failed,
                SUM(CASE WHEN event_type = 'opened' AND is_automated_scanner = FALSE THEN 1 ELSE 0 END) AS measured_opens,
                SUM(CASE WHEN event_type = 'clicked' AND is_automated_scanner = FALSE THEN 1 ELSE 0 END) AS measured_clicks,
                SUM(CASE WHEN event_type = 'complained' THEN 1 ELSE 0 END) AS complaints
            FROM analytics_email_event
            WHERE is_test = FALSE AND occurred_at >= :s AND occurred_at < :e
            GROUP BY email_scope
            """
        ),
        {"s": start_utc, "e": end_utc},
    ).mappings().all()

    by_scope = {
        "transactional": {"sent": 0, "delivered": 0, "bounced": 0, "failed": 0, "measured_opens": 0, "measured_clicks": 0, "complaints": 0},
        "marketing": {"sent": 0, "delivered": 0, "bounced": 0, "failed": 0, "measured_opens": 0, "measured_clicks": 0, "complaints": 0},
    }
    for r in rows:
        scope = "marketing" if str(r["email_scope"]) == "marketing" else "transactional"
        for k in by_scope[scope]:
            by_scope[scope][k] = int(r[k] or 0)

    total_sent = by_scope["transactional"]["sent"] + by_scope["marketing"]["sent"]
    total_delivered = by_scope["transactional"]["delivered"] + by_scope["marketing"]["delivered"]
    total_bounced = by_scope["transactional"]["bounced"] + by_scope["marketing"]["bounced"]
    total_failed = by_scope["transactional"]["failed"] + by_scope["marketing"]["failed"]

    top_campaigns = db.execute(
        text(
            """
            SELECT
                COALESCE(campaign_name, campaign_id, 'Campaign') AS name,
                SUM(CASE WHEN event_type = 'sent' THEN 1 ELSE 0 END) AS sent,
                SUM(CASE WHEN event_type = 'delivered' THEN 1 ELSE 0 END) AS delivered,
                SUM(CASE WHEN event_type = 'opened' AND is_automated_scanner = FALSE THEN 1 ELSE 0 END) AS measured_opens,
                SUM(CASE WHEN event_type = 'clicked' AND is_automated_scanner = FALSE THEN 1 ELSE 0 END) AS measured_clicks
            FROM analytics_email_event
            WHERE is_test = FALSE AND email_scope = 'marketing'
              AND occurred_at >= :s AND occurred_at < :e
            GROUP BY COALESCE(campaign_name, campaign_id, 'Campaign')
            ORDER BY sent DESC
            LIMIT 5
            """
        ),
        {"s": start_utc, "e": end_utc},
    ).mappings().all()

    return {
        "total_sent": total_sent,
        "total_delivered": total_delivered,
        "total_bounced": total_bounced,
        "total_failed": total_failed,
        "delivery_rate_pct": _pct(total_delivered, total_sent),
        "bounce_rate_pct": _pct(total_bounced, total_sent),
        "transactional": by_scope["transactional"],
        "marketing": {
            **by_scope["marketing"],
            "measured_open_rate_pct": _pct(
                by_scope["marketing"]["measured_opens"],
                by_scope["marketing"]["delivered"] or by_scope["marketing"]["sent"],
            ),
            "measured_click_rate_pct": _pct(
                by_scope["marketing"]["measured_clicks"],
                by_scope["marketing"]["delivered"] or by_scope["marketing"]["sent"],
            ),
        },
        "top_campaigns": [
            {
                "name": str(r["name"])[:56],
                "sent": int(r["sent"] or 0),
                "delivered": int(r["delivered"] or 0),
                "measured_opens": int(r["measured_opens"] or 0),
                "measured_clicks": int(r["measured_clicks"] or 0),
            }
            for r in top_campaigns
        ],
    }


def _query_messaging_stats(db: Session, start_utc: datetime, end_utc: datetime) -> Dict[str, Any]:
    row = db.execute(
        text(
            """
            SELECT
                SUM(CASE WHEN event_name = 'message_sent' THEN 1 ELSE 0 END) AS messages_sent,
                SUM(CASE WHEN event_name = 'message_delivered' THEN 1 ELSE 0 END) AS messages_delivered,
                SUM(CASE WHEN event_name = 'message_read' THEN 1 ELSE 0 END) AS messages_read,
                SUM(CASE WHEN event_name = 'conversation_started' THEN 1 ELSE 0 END) AS conversations_started,
                COUNT(DISTINCT sender_user_id) AS active_senders,
                COUNT(DISTINCT recipient_user_id) AS active_recipients,
                SUM(CASE WHEN event_name = 'message_sent' AND sender_account_type = 'buyer' THEN 1 ELSE 0 END) AS buyer_to_seller,
                SUM(CASE WHEN event_name = 'message_sent' AND sender_account_type IN ('seller', 'agent') THEN 1 ELSE 0 END) AS seller_to_buyer,
                AVG(CASE WHEN response_time_seconds IS NOT NULL AND response_time_seconds > 0 THEN response_time_seconds END) AS avg_response_seconds
            FROM analytics_message_event
            WHERE is_test = FALSE AND occurred_at >= :s AND occurred_at < :e
            """
        ),
        {"s": start_utc, "e": end_utc},
    ).mappings().first()

    sent = int(row["messages_sent"] or 0) if row else 0
    read = int(row["messages_read"] or 0) if row else 0
    return {
        "messages_sent": sent,
        "messages_delivered": int(row["messages_delivered"] or 0) if row else 0,
        "messages_read": read,
        "read_rate_pct": _pct(read, sent),
        "conversations_started": int(row["conversations_started"] or 0) if row else 0,
        "active_senders": int(row["active_senders"] or 0) if row else 0,
        "active_recipients": int(row["active_recipients"] or 0) if row else 0,
        "buyer_to_seller": int(row["buyer_to_seller"] or 0) if row else 0,
        "seller_to_buyer": int(row["seller_to_buyer"] or 0) if row else 0,
        "avg_response_minutes": round(float(row["avg_response_seconds"] or 0.0) / 60.0, 1) if row else 0.0,
    }


def _query_recent_registered_visitors(
    db: Session, start_utc: datetime, end_utc: datetime, limit: int = 10
) -> List[Dict[str, Any]]:
    rows = db.execute(
        text(
            """
            SELECT
                s.user_id,
                COALESCE(u.full_name, 'Registered User') AS full_name,
                COALESCE(s.account_type, 'buyer') AS account_type,
                COALESCE(NULLIF(TRIM(s.city), ''), 'Unknown City') AS city,
                COALESCE(NULLIF(TRIM(s.country), ''), 'Unknown') AS country,
                s.platform,
                COALESCE(s.current_activity, 'Browsing') AS current_activity,
                s.page_views,
                s.searches_count,
                s.last_seen_at
            FROM analytics_session s
            JOIN "user" u ON u.id = s.user_id
            WHERE s.is_test = FALSE
              AND s.is_registered = TRUE
              AND s.last_seen_at >= :s AND s.last_seen_at <= :e
            ORDER BY s.last_seen_at DESC
            LIMIT :lim
            """
        ),
        {"s": start_utc, "e": end_utc, "lim": limit},
    ).mappings().all()

    out: List[Dict[str, Any]] = []
    seen_users = set()
    for r in rows:
        uid = int(r["user_id"])
        if uid in seen_users:
            continue
        seen_users.add(uid)
        last_seen = r["last_seen_at"]
        last_str = ""
        if isinstance(last_seen, datetime):
            dt_aware = last_seen if last_seen.tzinfo else last_seen.replace(tzinfo=timezone.utc)
            last_str = dt_aware.astimezone(EAT_TZ).strftime("%H:%M EAT")
        else:
            last_str = str(last_seen or "")[:16]
        out.append(
            {
                "user_id": uid,
                "full_name": str(r["full_name"] or f"User #{uid}"),
                "account_type": str(r["account_type"] or "buyer").title(),
                "location": f"{r['city']}, {r['country']}",
                "platform": str(r["platform"] or "web").title(),
                "current_activity": str(r["current_activity"] or "Browsing").replace("_", " ").title(),
                "page_views": int(r["page_views"] or 0),
                "searches": int(r["searches_count"] or 0),
                "last_active_eat": last_str,
            }
        )
    return out


def _collect_infrastructure_health(db: Session, frontend_errors: int, now_utc: datetime) -> Dict[str, Any]:
    db_ok = True
    db_active_connections: Optional[int] = None
    db_max_connections: int = 25
    try:
        db.execute(text("SELECT 1"))
        if _dialect_supports_concat(db):
            conn_row = db.execute(
                text(
                    "SELECT COUNT(*) AS active_conns FROM pg_stat_activity WHERE datname = current_database()"
                )
            ).mappings().first()
            if conn_row:
                db_active_connections = int(conn_row["active_conns"] or 0)
    except Exception:
        db.rollback()
        db_ok = False

    redis_ok = False
    redis_memory_mb: Optional[float] = None
    live_snap = {"active_visitors": 0, "active_sessions": 0, "by_platform": {}}
    try:
        live_snap = session_manager.get_live_snapshot()
        r = session_manager._ensure_redis()
        if r is not None:
            r.ping()
            redis_ok = True
            info = r.info("memory")
            if info and info.get("used_memory"):
                redis_memory_mb = round(float(info["used_memory"]) / (1024 * 1024), 1)
    except Exception:
        redis_ok = False

    # Best-effort Prometheus API health snapshot (short timeout so reports never block)
    api_5xx_1h: Optional[int] = None
    api_up: Optional[bool] = None
    prom_url = (settings.PROMETHEUS_URL or "").rstrip("/")
    if prom_url and settings.ENVIRONMENT != "test":
        try:
            import requests

            r_up = requests.get(
                f"{prom_url}/api/v1/query",
                params={"query": 'up{job="suqafuran-backend"}'},
                timeout=2,
            )
            if r_up.ok:
                res = r_up.json().get("data", {}).get("result", [])
                if res:
                    api_up = float(res[0]["value"][1]) >= 1.0
            r_err = requests.get(
                f"{prom_url}/api/v1/query",
                params={"query": 'sum(increase(http_requests_total{status=~"5.."}[1h]))'},
                timeout=2,
            )
            if r_err.ok:
                res = r_err.json().get("data", {}).get("result", [])
                if res:
                    api_5xx_1h = int(round(float(res[0]["value"][1])))
        except Exception:
            pass

    # Outstanding alerts in the last 24h
    since_24h = now_utc - timedelta(hours=24)
    recent_alerts = db.exec(
        select(AnalyticsCriticalAlertLog)
        .where(AnalyticsCriticalAlertLog.triggered_at >= since_24h)
        .order_by(AnalyticsCriticalAlertLog.triggered_at.desc())
        .limit(8)
    ).all()

    alerts_out = [
        {
            "alert_type": a.alert_type,
            "severity": a.severity,
            "title": a.title,
            "summary": a.summary,
            "status": a.status,
            "triggered_at_eat": (
                a.triggered_at.replace(tzinfo=timezone.utc)
                if a.triggered_at.tzinfo is None
                else a.triggered_at
            )
            .astimezone(EAT_TZ)
            .strftime("%d %b %H:%M EAT"),
        }
        for a in recent_alerts
    ]

    return {
        "database_ok": db_ok,
        "db_active_connections": db_active_connections,
        "db_max_connections": db_max_connections,
        "redis_ok": redis_ok,
        "redis_memory_mb": redis_memory_mb,
        "api_up": api_up,
        "api_5xx_1h": api_5xx_1h,
        "frontend_errors": frontend_errors,
        "live_active_visitors": int(live_snap.get("active_visitors", 0)),
        "live_active_sessions": int(live_snap.get("active_sessions", 0)),
        "live_by_platform": live_snap.get("by_platform", {}),
        "outstanding_alerts": alerts_out,
    }


def _build_recommendations(report: Dict[str, Any]) -> List[Dict[str, str]]:
    """Derive concise, actionable recommendations strictly from observed production metrics."""
    recs: List[Dict[str, str]] = []
    searches = report["search"]
    otp = report["otp"]
    email = report["email"]
    funnel = report["funnel"]
    messaging = report["messaging"]
    infra = report["infrastructure"]
    cities = report["top_cities"]

    if searches["zero_result_terms"]:
        top_gaps = ", ".join(f'"{t["query"]}" ({t["searches"]})' for t in searches["zero_result_terms"][:3])
        recs.append(
            {
                "priority": "Growth",
                "title": "Close High-Demand Inventory Gaps",
                "detail": (
                    f"{searches['zero_result_searches']} searches ({searches['zero_result_rate_pct']}%) returned zero results. "
                    f"Prioritize onboarding sellers or improving search synonyms for: {top_gaps}."
                ),
            }
        )

    if otp["otp_delivery_failed"] > 0 or (otp["otp_requested"] >= 5 and otp["otp_conversion_pct"] < 70.0):
        recs.append(
            {
                "priority": "High",
                "title": "Inspect OTP Delivery & Verification Drop-Off",
                "detail": (
                    f"{otp['otp_delivery_failed']} OTP delivery failures and {otp['otp_verify_failed']} failed verifications "
                    f"(conversion {otp['otp_conversion_pct']}%). Review Dashboard 09 (OTP & Password Reset Security) for provider errors."
                ),
            }
        )

    if otp["suspicious_reset_accounts"] > 0:
        recs.append(
            {
                "priority": "Security",
                "title": "Review Repeated Password-Reset Activity",
                "detail": (
                    f"{otp['suspicious_reset_accounts']} hashed account identifier(s) triggered 3+ password reset attempts "
                    "in this reporting window. Check rate-limit telemetry in Dashboard 09."
                ),
            }
        )

    if email["total_bounced"] + email["total_failed"] > 0:
        recs.append(
            {
                "priority": "Operations",
                "title": "Audit Email Bounces & Failures",
                "detail": (
                    f"{email['total_bounced']} bounced and {email['total_failed']} failed emails "
                    f"(delivery rate {email['delivery_rate_pct']}%). Review Resend webhook logs in Dashboard 10."
                ),
            }
        )

    if funnel["signups_started"] >= 5 and funnel["signup_completion_pct"] < 60.0:
        recs.append(
            {
                "priority": "Conversion",
                "title": "Reduce Registration Funnel Friction",
                "detail": (
                    f"Only {funnel['signup_completion_pct']}% of visitors who started signup completed registration "
                    f"({funnel['signups_completed']}/{funnel['signups_started']}). Audit mobile form and OTP latency."
                ),
            }
        )

    if messaging["messages_sent"] >= 5 and messaging["read_rate_pct"] < 50.0:
        recs.append(
            {
                "priority": "Marketplace",
                "title": "Nudge Sellers for Faster Buyer Replies",
                "detail": (
                    f"Buyer-seller message read rate is {messaging['read_rate_pct']}% across {messaging['messages_sent']} messages "
                    f"(avg response {messaging['avg_response_minutes']} min). Verify push & email message alerts."
                ),
            }
        )

    if infra["db_active_connections"] is not None and infra["db_active_connections"] >= 19:
        recs.append(
            {
                "priority": "Critical",
                "title": "Monitor PostgreSQL Connection Budget",
                "detail": (
                    f"PostgreSQL is using {infra['db_active_connections']}/{infra['db_max_connections']} connections. "
                    "Verify idle worker pools before peak traffic."
                ),
            }
        )

    if not recs:
        top_city_hint = (
            f"Top traffic hub is {cities[0]['city']}, {cities[0]['country']} ({cities[0]['sessions']} sessions)."
            if cities
            else "All monitored systems are operating cleanly with zero active failure spikes."
        )
        recs.append(
            {
                "priority": "Healthy",
                "title": "Platform Operating Normally",
                "detail": (
                    f"{top_city_hint} Continue monitoring conversion trends and regional seller onboarding on Grafana."
                ),
            }
        )
    return recs[:6]


def collect_report_data(
    db: Session,
    report_type: str,
    *,
    now_utc: Optional[datetime] = None,
    include_registered_names: bool = True,
    grafana_base_url: Optional[str] = None,
) -> Dict[str, Any]:
    """Assemble the complete, real-data intelligence payload for Morning, Midday, or Evening."""
    window = compute_report_window(report_type, now_utc=now_utc)
    start_utc = window["period_start_utc"]
    end_utc = window["period_end_utc"]
    ref_utc = now_utc or datetime.now(timezone.utc)

    visitors = _query_visitor_summary(db, start_utc, end_utc)
    top_cities = _query_top_cities(db, start_utc, end_utc, limit=8)
    search = _query_search_intelligence(db, start_utc, end_utc)
    funnel = _query_funnel_and_registrations(db, start_utc, end_utc, visitors["total_sessions"])
    catalog = _query_products_categories_sellers(db, start_utc, end_utc)
    otp = _query_otp_and_password_reset(db, start_utc, end_utc)
    email = _query_email_performance(db, start_utc, end_utc)
    messaging = _query_messaging_stats(db, start_utc, end_utc)
    infra = _collect_infrastructure_health(db, funnel["frontend_errors"], ref_utc)

    overnight: Optional[Dict[str, Any]] = None
    if window["overnight_start_utc"] and window["overnight_end_utc"]:
        overnight = _query_visitor_summary(db, window["overnight_start_utc"], window["overnight_end_utc"])

    comparison: Optional[Dict[str, Any]] = None
    if window["comparison_start_utc"] and window["comparison_end_utc"]:
        prev_v = _query_visitor_summary(db, window["comparison_start_utc"], window["comparison_end_utc"])
        prev_s = _query_search_intelligence(db, window["comparison_start_utc"], window["comparison_end_utc"])
        prev_f = _query_funnel_and_registrations(
            db, window["comparison_start_utc"], window["comparison_end_utc"], prev_v["total_sessions"]
        )
        prev_m = _query_messaging_stats(db, window["comparison_start_utc"], window["comparison_end_utc"])
        comparison = {
            "visitors_delta_pct": _delta_pct(visitors["unique_visitors"], prev_v["unique_visitors"]),
            "sessions_delta_pct": _delta_pct(visitors["total_sessions"], prev_v["total_sessions"]),
            "searches_delta_pct": _delta_pct(search["total_searches"], prev_s["total_searches"]),
            "registrations_delta_pct": _delta_pct(funnel["new_registrations"], prev_f["new_registrations"]),
            "messages_delta_pct": _delta_pct(messaging["messages_sent"], prev_m["messages_sent"]),
            "prev_unique_visitors": prev_v["unique_visitors"],
            "prev_total_sessions": prev_v["total_sessions"],
            "prev_registrations": prev_f["new_registrations"],
        }

    registered_visitors: List[Dict[str, Any]] = []
    if include_registered_names and window["report_type"] in ("midday", "evening"):
        registered_visitors = _query_recent_registered_visitors(db, start_utc, end_utc, limit=10)

    titles = {
        "morning": "Morning Intelligence Report",
        "midday": "Midday Intelligence Report",
        "evening": "Evening Intelligence Report",
    }
    report: Dict[str, Any] = {
        "report_type": window["report_type"],
        "title": titles[window["report_type"]],
        "window": window,
        "grafana_base_url": (grafana_base_url or settings.GRAFANA_PUBLIC_URL or "https://monitor.suqafuran.com").rstrip("/"),
        "visitors": visitors,
        "overnight": overnight,
        "comparison": comparison,
        "top_cities": top_cities,
        "search": search,
        "funnel": funnel,
        "catalog": catalog,
        "otp": otp,
        "email": email,
        "messaging": messaging,
        "registered_visitors": registered_visitors,
        "infrastructure": infra,
    }
    report["recommendations"] = _build_recommendations(report)
    return report


def _plural(count: int, singular: str, plural: Optional[str] = None) -> str:
    word = singular if count == 1 else (plural or f"{singular}s")
    return f"{count:,} {word}"


def _format_location(city: str, country: str) -> str:
    c = (city or "").strip()
    co = (country or "").strip()
    c_unknown = not c or c.lower() in ("unknown", "unknown city")
    co_unknown = not co or co.lower() == "unknown"
    if c_unknown and co_unknown:
        return "Unresolved Location"
    if c_unknown:
        return f"Unresolved City ({co})"
    if co_unknown:
        return c
    return f"{c}, {co}"


def _delta_badge(delta: Optional[float]) -> str:
    if delta is None:
        return ""
    if delta > 0:
        return (
            '<span class="badge-pos" style="display:inline-block;padding:3px 9px;border-radius:999px;'
            'background:#dcfce7;color:#14532d;border:1px solid #86efac;font-size:12px;font-weight:700;'
            'font-variant-numeric:tabular-nums;line-height:1.2;">&#9650; +'
            f'{delta}%</span>'
        )
    if delta < 0:
        return (
            '<span class="badge-neg" style="display:inline-block;padding:3px 9px;border-radius:999px;'
            'background:#fee2e2;color:#7f1d1d;border:1px solid #fca5a5;font-size:12px;font-weight:700;'
            'font-variant-numeric:tabular-nums;line-height:1.2;">&#9660; '
            f'{delta}%</span>'
        )
    return (
        '<span class="badge-flat" style="display:inline-block;padding:3px 9px;border-radius:999px;'
        'background:#f1f5f9;color:#334155;border:1px solid #cbd5e1;font-size:12px;font-weight:700;'
        'font-variant-numeric:tabular-nums;line-height:1.2;">&#8212; 0%</span>'
    )


def _kpi_card(label: str, value: str, subtext: str, accent: str = "#c2410c", delta: Optional[float] = None) -> str:
    return f"""
    <td width="50%" valign="top" class="stack-col" style="padding:6px;">
      <table width="100%" cellpadding="0" cellspacing="0" border="0" class="card-surface" style="background:#ffffff;border:1px solid #cbd5e1;border-radius:12px;">
        <tr>
          <td style="padding:16px 18px;">
            <table width="100%" cellpadding="0" cellspacing="0" border="0">
              <tr>
                <td style="font-size:13px;font-weight:600;color:#475569;line-height:1.4;">
                  <span style="display:inline-block;width:8px;height:8px;border-radius:999px;background:{accent};margin-right:7px;vertical-align:middle;" aria-hidden="true"></span>{escape(label)}
                </td>
                <td align="right" valign="middle">{_delta_badge(delta)}</td>
              </tr>
            </table>
            <div class="kpi-val" style="font-size:30px;line-height:1.2;font-weight:800;color:#0f172a;margin-top:10px;letter-spacing:-0.02em;font-variant-numeric:tabular-nums;">{escape(value)}</div>
            <div class="muted-text" style="font-size:13px;color:#334155;margin-top:6px;line-height:1.45;">{escape(subtext)}</div>
          </td>
        </tr>
      </table>
    </td>
    """


def _section_header(title: str, subtitle: str = "") -> str:
    sub_html = (
        f'<div class="muted-text" style="font-size:13px;color:#475569;margin-top:4px;line-height:1.45;">{escape(subtitle)}</div>'
        if subtitle
        else ""
    )
    return f"""
    <tr>
      <td style="padding:26px 28px 10px 28px;">
        <h2 class="section-title" style="margin:0;font-size:17px;line-height:1.3;font-weight:800;color:#0f172a;letter-spacing:-0.015em;text-wrap:balance;">{escape(title)}</h2>
        {sub_html}
      </td>
    </tr>
    """


def _bar_row(label: str, right_label: str, pct: float, bar_color: str = "#c2410c") -> str:
    width = max(min(int(round(pct)), 100), 3 if pct > 0 else 0)
    return f"""
    <tr>
      <td style="padding:8px 0;">
        <table width="100%" cellpadding="0" cellspacing="0" border="0">
          <tr>
            <td style="font-size:14px;font-weight:600;color:#0f172a;line-height:1.4;padding-right:12px;">{escape(label)}</td>
            <td align="right" style="font-size:13px;color:#334155;font-weight:600;white-space:nowrap;font-variant-numeric:tabular-nums;">{escape(right_label)}</td>
          </tr>
          <tr>
            <td colspan="2" style="padding-top:6px;">
              <div class="bar-track" style="width:100%;height:8px;background:#e2e8f0;border-radius:999px;overflow:hidden;">
                <div style="width:{width}%;height:8px;background:{bar_color};border-radius:999px;"></div>
              </div>
            </td>
          </tr>
        </table>
      </td>
    </tr>
    """


def _build_executive_summary(report: Dict[str, Any]) -> str:
    v = report["visitors"]
    s = report["search"]
    f = report["funnel"]
    msg = report["messaging"]
    comp = report.get("comparison") or {}

    delta = comp.get("visitors_delta_pct")
    if delta is not None and delta != 0:
        trend_phrase = f" ({'+' if delta > 0 else ''}{delta}% vs. the previous comparable period)"
    else:
        trend_phrase = ""

    parts = [
        f"Suqafuran recorded {_plural(v['unique_visitors'], 'unique visitor')}{trend_phrase} across {_plural(v['total_sessions'], 'session')}",
        f"{_plural(f['new_registrations'], 'new registration')}",
        f"and {_plural(s['total_searches'], 'marketplace search')}.",
    ]
    summary = f"{parts[0]}, {parts[1]}, {parts[2]}"
    if s["zero_result_searches"] > 0:
        summary += f" {_plural(s['zero_result_searches'], 'search', 'searches')} ({s['zero_result_rate_pct']}%) returned zero results, highlighting immediate inventory opportunities."
    elif msg["messages_sent"] > 0:
        summary += f" Buyers and sellers exchanged {_plural(msg['messages_sent'], 'message')} with a {msg['read_rate_pct']}% read rate."
    return summary


def render_intelligence_report_html(report: Dict[str, Any]) -> Tuple[str, str]:
    """Render an executive, accessible, responsive HTML intelligence email.

    Applies Modern Web Guidance (typography, WCAG contrast, semantic tables,
    light/dark & forced-colors support) with rock-solid inline fallbacks for
    Gmail, Apple Mail, and Outlook. Returns (subject, html_body).
    """
    rt = report["report_type"]
    win = report["window"]
    v = report["visitors"]
    s = report["search"]
    f = report["funnel"]
    otp = report["otp"]
    em = report["email"]
    msg = report["messaging"]
    cat = report["catalog"]
    infra = report["infrastructure"]
    comp = report.get("comparison") or {}
    g_url = report["grafana_base_url"]

    edition_meta = {
        "morning": ("#9a3412", "#ffedd5", "#fdba74", "07:00 EAT • Morning Edition"),
        "midday": ("#075985", "#e0f2fe", "#7dd3fc", "12:00 EAT • Midday Edition"),
        "evening": ("#5b21b6", "#ede9fe", "#c4b5fd", "17:00 EAT • Evening Edition"),
    }
    pill_fg, pill_bg, pill_border, edition_label = edition_meta.get(
        rt, ("#9a3412", "#ffedd5", "#fdba74", "Daily Intelligence Edition")
    )

    subject_date = win["report_date_eat"]
    subject = f"Suqafuran {report['title']} — {subject_date} ({v['unique_visitors']} Visitors, {f['new_registrations']} Signups)"
    exec_summary = _build_executive_summary(report)

    partial_banner = ""
    if win["is_partial_period"]:
        partial_banner = (
            '<tr><td style="padding:14px 28px 0 28px;">'
            '<div style="background:#fffbeb;border:1px solid #f59e0b;border-left:4px solid #d97706;border-radius:10px;padding:12px 16px;font-size:13px;line-height:1.5;color:#78350f;">'
            '<strong>&#9201; Incomplete Reporting Period:</strong> '
            f'{escape(win["period_label"])}. Metrics reflect live production telemetry recorded through {escape(win["generated_at_eat"])}.'
            "</div></td></tr>"
        )

    # ── 2×2 Spacious Executive KPI Grid ─────────────────────────────────────
    kpi_row_1 = (
        _kpi_card(
            "Unique Visitors",
            f"{v['unique_visitors']:,}",
            f"{_plural(v['total_sessions'], 'session')} • {v['registered_visitors']} registered, {v['anonymous_visitors']} anonymous",
            accent="#c2410c",
            delta=comp.get("visitors_delta_pct"),
        )
        + _kpi_card(
            "Registrations",
            f"{f['new_registrations']:,}",
            f"{_plural(f['buyer_signups'], 'buyer')}, {_plural(f['seller_signups'], 'seller')} ({f['registration_conversion_pct']}% conv.)",
            accent="#15803d",
            delta=comp.get("registrations_delta_pct"),
        )
    )
    kpi_row_2 = (
        _kpi_card(
            "Marketplace Searches",
            f"{s['total_searches']:,}",
            f"{s['zero_result_searches']} zero-result ({s['zero_result_rate_pct']}%) • {s['click_through_rate_pct']}% CTR",
            accent="#1d4ed8",
            delta=comp.get("searches_delta_pct"),
        )
        + _kpi_card(
            "Messages Sent",
            f"{msg['messages_sent']:,}",
            f"{_plural(msg['conversations_started'], 'new chat')} • {msg['read_rate_pct']}% read • {msg['avg_response_minutes']}m reply",
            accent="#6d28d9",
            delta=comp.get("messages_delta_pct"),
        )
    )

    # ── Clean Overnight / Live Pulse Strip (High-Contrast Tinted Surface) ──
    highlight_strip = ""
    if rt == "morning" and report.get("overnight"):
        ov = report["overnight"]
        highlight_strip = f"""
        <tr>
          <td style="padding:12px 28px 0 28px;">
            <table width="100%" cellpadding="0" cellspacing="0" border="0" class="subtle-surface" style="background:#f8fafc;border:1px solid #cbd5e1;border-left:4px solid #c2410c;border-radius:10px;">
              <tr>
                <td style="padding:14px 18px;">
                  <div style="font-size:13px;font-weight:700;color:#9a3412;line-height:1.4;">&#9790; Overnight Pulse (22:00 EAT – Present)</div>
                  <div style="font-size:14px;color:#0f172a;margin-top:4px;line-height:1.55;">
                    <strong>{_plural(ov['unique_visitors'], 'overnight visitor')}</strong> across
                    <strong>{_plural(ov['total_sessions'], 'session')}</strong>
                    ({ov['registered_visitors']} registered, {ov['anonymous_visitors']} anonymous, {_plural(ov['page_views'], 'page view')}).
                    Live right now: <strong style="color:#15803d;">&#9679; {_plural(infra['live_active_visitors'], 'active visitor')}</strong>.
                  </div>
                </td>
              </tr>
            </table>
          </td>
        </tr>
        """
    elif rt == "midday":
        plat_parts = ", ".join(
            f"{k.title()}: {cnt}" for k, cnt in (infra.get("live_by_platform") or {}).items()
        ) or "No active sessions right now"
        highlight_strip = f"""
        <tr>
          <td style="padding:12px 28px 0 28px;">
            <table width="100%" cellpadding="0" cellspacing="0" border="0" class="subtle-surface" style="background:#f0f9ff;border:1px solid #7dd3fc;border-left:4px solid #0369a1;border-radius:10px;">
              <tr>
                <td style="padding:14px 18px;">
                  <div style="font-size:13px;font-weight:700;color:#075985;line-height:1.4;">&#9679; Live Activity Right Now</div>
                  <div style="font-size:14px;color:#0f172a;margin-top:4px;line-height:1.55;">
                    <strong>{_plural(infra['live_active_visitors'], 'active visitor')}</strong> across
                    <strong>{_plural(infra['live_active_sessions'], 'live session')}</strong> ({escape(plat_parts)}).
                  </div>
                </td>
              </tr>
            </table>
          </td>
        </tr>
        """
    elif rt == "evening":
        highlight_strip = f"""
        <tr>
          <td style="padding:12px 28px 0 28px;">
            <table width="100%" cellpadding="0" cellspacing="0" border="0" class="subtle-surface" style="background:#f5f3ff;border:1px solid #c4b5fd;border-left:4px solid #6d28d9;border-radius:10px;">
              <tr>
                <td style="padding:14px 18px;">
                  <div style="font-size:13px;font-weight:700;color:#5b21b6;line-height:1.4;">Daily Composition &amp; Prior-Day Baseline</div>
                  <div style="font-size:14px;color:#0f172a;margin-top:4px;line-height:1.55;">
                    New Sessions: <strong>{v['new_visitors']:,}</strong> &nbsp;&bull;&nbsp;
                    Returning: <strong>{v['returning_visitors']:,}</strong> &nbsp;&bull;&nbsp;
                    Registered: <strong>{v['registered_visitors']:,}</strong> &nbsp;&bull;&nbsp;
                    Anonymous: <strong>{v['anonymous_visitors']:,}</strong> &nbsp;&bull;&nbsp;
                    Prior Day Visitors: <strong>{comp.get('prev_unique_visitors', 0):,}</strong>
                  </div>
                </td>
              </tr>
            </table>
          </td>
        </tr>
        """

    # ── Top Visitor Cities (Full-Width Clean Semantic Table + Visual Bar) ──
    if report["top_cities"]:
        city_rows = "".join(
            f"""
            <tr style="background:{'#f8fafc' if i % 2 else '#ffffff'};">
              <td style="padding:10px 14px;font-size:14px;font-weight:600;color:#0f172a;border-bottom:1px solid #e2e8f0;line-height:1.4;">
                {escape(_format_location(c['city'], c['country']))}
                <div style="width:100%;height:5px;background:#e2e8f0;border-radius:999px;margin-top:6px;overflow:hidden;">
                  <div style="width:{max(min(int(round(c['share_pct'])), 100), 4)}%;height:5px;background:#c2410c;border-radius:999px;"></div>
                </div>
              </td>
              <td align="right" valign="top" style="padding:10px 14px;font-size:14px;font-weight:700;color:#0f172a;border-bottom:1px solid #e2e8f0;white-space:nowrap;font-variant-numeric:tabular-nums;">{c['sessions']:,}</td>
              <td align="right" valign="top" style="padding:10px 14px;font-size:14px;color:#334155;border-bottom:1px solid #e2e8f0;white-space:nowrap;font-variant-numeric:tabular-nums;">{c['visitors']:,}</td>
              <td align="right" valign="top" style="padding:10px 14px;font-size:13px;font-weight:700;color:#9a3412;border-bottom:1px solid #e2e8f0;white-space:nowrap;font-variant-numeric:tabular-nums;">{c['share_pct']}%</td>
            </tr>
            """
            for i, c in enumerate(report["top_cities"][:6])
        )
    else:
        city_rows = '<tr><td colspan="4" style="padding:14px;font-size:14px;color:#475569;">No city-level visitor sessions recorded in this period.</td></tr>'

    # ── Customer Journey Funnel (Full-Width Clean Progress Bars) ───────────
    funnel_colors = ["#0f172a", "#1d4ed8", "#0369a1", "#0f766e", "#b45309", "#15803d"]
    funnel_bars = "".join(
        _bar_row(
            st["label"],
            f"{st['count']:,} ({st['pct']}%)",
            st["pct"],
            bar_color=funnel_colors[idx % len(funnel_colors)],
        )
        for idx, st in enumerate(f["funnel_stages"])
    )

    # ── Registered Visitors Table (Midday & Evening where authorized) ──────
    reg_visitors_section = ""
    if report["registered_visitors"]:
        rv_rows = "".join(
            f"""
            <tr style="background:{'#f8fafc' if i % 2 else '#ffffff'};">
              <td style="padding:10px 12px;font-size:13px;font-weight:700;color:#0f172a;border-bottom:1px solid #e2e8f0;">{escape(rv['full_name'])}</td>
              <td style="padding:10px 12px;font-size:13px;color:#334155;border-bottom:1px solid #e2e8f0;">{escape(rv['account_type'])}</td>
              <td style="padding:10px 12px;font-size:13px;color:#334155;border-bottom:1px solid #e2e8f0;">{escape(rv['location'])}</td>
              <td style="padding:10px 12px;font-size:13px;color:#334155;border-bottom:1px solid #e2e8f0;">{escape(rv['platform'])}</td>
              <td style="padding:10px 12px;font-size:13px;color:#0f172a;border-bottom:1px solid #e2e8f0;">{escape(rv['current_activity'])}</td>
              <td align="right" style="padding:10px 12px;font-size:13px;color:#475569;border-bottom:1px solid #e2e8f0;white-space:nowrap;font-variant-numeric:tabular-nums;">{escape(rv['last_active_eat'])}</td>
            </tr>
            """
            for i, rv in enumerate(report["registered_visitors"][:8])
        )
        reg_visitors_section = (
            _section_header(
                "Registered Visitors Activity",
                "Authenticated backend sessions only — never self-reported by the client",
            )
            + f"""
            <tr>
              <td style="padding:0 28px;">
                <table width="100%" cellpadding="0" cellspacing="0" border="0" class="data-table" style="border:1px solid #cbd5e1;border-radius:10px;overflow:hidden;border-collapse:separate;">
                  <thead>
                    <tr style="background:#f1f5f9;">
                      <th scope="col" align="left" style="padding:10px 12px;font-size:12px;font-weight:700;color:#334155;border-bottom:1px solid #cbd5e1;">Visitor</th>
                      <th scope="col" align="left" style="padding:10px 12px;font-size:12px;font-weight:700;color:#334155;border-bottom:1px solid #cbd5e1;">Account</th>
                      <th scope="col" align="left" style="padding:10px 12px;font-size:12px;font-weight:700;color:#334155;border-bottom:1px solid #cbd5e1;">Location</th>
                      <th scope="col" align="left" style="padding:10px 12px;font-size:12px;font-weight:700;color:#334155;border-bottom:1px solid #cbd5e1;">Platform</th>
                      <th scope="col" align="left" style="padding:10px 12px;font-size:12px;font-weight:700;color:#334155;border-bottom:1px solid #cbd5e1;">Activity</th>
                      <th scope="col" align="right" style="padding:10px 12px;font-size:12px;font-weight:700;color:#334155;border-bottom:1px solid #cbd5e1;">Last Active</th>
                    </tr>
                  </thead>
                  <tbody>{rv_rows}</tbody>
                </table>
              </td>
            </tr>
            """
        )

    # ── Search Intelligence Tables (Spacious & Uncramped) ───────────────────
    pop_search_rows = "".join(
        f"""
        <tr style="background:{'#f8fafc' if i % 2 else '#ffffff'};">
          <td style="padding:10px 14px;font-size:14px;font-weight:600;color:#0f172a;border-bottom:1px solid #e2e8f0;overflow-wrap:break-word;">{escape(t['query'])}</td>
          <td align="right" style="padding:10px 14px;font-size:14px;color:#0f172a;font-weight:700;border-bottom:1px solid #e2e8f0;white-space:nowrap;font-variant-numeric:tabular-nums;">{t['searches']:,}</td>
          <td align="right" style="padding:10px 14px;font-size:14px;color:#475569;border-bottom:1px solid #e2e8f0;white-space:nowrap;font-variant-numeric:tabular-nums;">{t['avg_results']}</td>
        </tr>
        """
        for i, t in enumerate(s["popular_terms"][:6])
    ) or '<tr><td colspan="3" style="padding:14px;font-size:14px;color:#475569;">No searches recorded in this period.</td></tr>'

    zero_search_rows = "".join(
        f"""
        <tr style="background:{'#fff7ed' if i % 2 else '#ffffff'};">
          <td style="padding:10px 14px;font-size:14px;font-weight:600;color:#9a3412;border-bottom:1px solid #fed7aa;overflow-wrap:break-word;">{escape(t['query'])}</td>
          <td align="right" style="padding:10px 14px;font-size:14px;color:#9a3412;font-weight:700;border-bottom:1px solid #fed7aa;white-space:nowrap;font-variant-numeric:tabular-nums;">{t['searches']:,}</td>
          <td align="right" style="padding:10px 14px;font-size:13px;color:#7c2d12;border-bottom:1px solid #fed7aa;white-space:nowrap;">{escape(_format_location(t['top_location'], ''))}</td>
        </tr>
        """
        for i, t in enumerate(s["zero_result_terms"][:6])
    ) or '<tr><td colspan="3" style="padding:14px;font-size:14px;color:#475569;">No zero-result searches in this period.</td></tr>'

    # ── Product, Category & Seller Performance ──────────────────────────────
    prod_rows = "".join(
        f"""
        <tr style="background:{'#f8fafc' if i % 2 else '#ffffff'};">
          <td style="padding:10px 14px;font-size:14px;font-weight:600;color:#0f172a;border-bottom:1px solid #e2e8f0;overflow-wrap:break-word;">{escape(p['title'])}</td>
          <td style="padding:10px 14px;font-size:13px;color:#475569;border-bottom:1px solid #e2e8f0;">{escape(p['category'])}</td>
          <td align="right" style="padding:10px 14px;font-size:14px;font-weight:700;color:#0f172a;border-bottom:1px solid #e2e8f0;white-space:nowrap;font-variant-numeric:tabular-nums;">{p['views']:,}</td>
          <td align="right" style="padding:10px 14px;font-size:14px;font-weight:700;color:#15803d;border-bottom:1px solid #e2e8f0;white-space:nowrap;font-variant-numeric:tabular-nums;">{p['contacts']:,}</td>
        </tr>
        """
        for i, p in enumerate(cat["top_products"][:5])
    ) or '<tr><td colspan="4" style="padding:14px;font-size:14px;color:#475569;">No product view events recorded in this period.</td></tr>'

    seller_block = ""
    if cat["top_sellers"]:
        s_rows = "".join(
            f"""
            <tr style="background:{'#f8fafc' if i % 2 else '#ffffff'};">
              <td style="padding:10px 14px;font-size:14px;font-weight:600;color:#0f172a;border-bottom:1px solid #e2e8f0;">{escape(sl['seller_name'])}</td>
              <td align="right" style="padding:10px 14px;font-size:14px;color:#475569;border-bottom:1px solid #e2e8f0;font-variant-numeric:tabular-nums;">{sl['active_listings']:,}</td>
              <td align="right" style="padding:10px 14px;font-size:14px;color:#0f172a;font-weight:700;border-bottom:1px solid #e2e8f0;font-variant-numeric:tabular-nums;">{sl['listing_views']:,}</td>
              <td align="right" style="padding:10px 14px;font-size:14px;color:#15803d;font-weight:700;border-bottom:1px solid #e2e8f0;font-variant-numeric:tabular-nums;">{sl['buyer_contacts']:,}</td>
            </tr>
            """
            for i, sl in enumerate(cat["top_sellers"])
        )
        seller_block = f"""
        <div style="font-size:13px;font-weight:700;color:#334155;margin:16px 0 8px 0;">Top Seller Performance</div>
        <table width="100%" cellpadding="0" cellspacing="0" border="0" class="data-table" style="border:1px solid #cbd5e1;border-radius:10px;overflow:hidden;border-collapse:separate;">
          <thead>
            <tr style="background:#f1f5f9;">
              <th scope="col" align="left" style="padding:10px 14px;font-size:12px;font-weight:700;color:#334155;border-bottom:1px solid #cbd5e1;">Seller</th>
              <th scope="col" align="right" style="padding:10px 14px;font-size:12px;font-weight:700;color:#334155;border-bottom:1px solid #cbd5e1;">Listings</th>
              <th scope="col" align="right" style="padding:10px 14px;font-size:12px;font-weight:700;color:#334155;border-bottom:1px solid #cbd5e1;">Views</th>
              <th scope="col" align="right" style="padding:10px 14px;font-size:12px;font-weight:700;color:#334155;border-bottom:1px solid #cbd5e1;">Contacts</th>
            </tr>
          </thead>
          <tbody>{s_rows}</tbody>
        </table>
        """

    # ── Infrastructure Health Cards (2×2 Grid, Icon + Text Status Pills) ───
    def _status_pill(ok: Optional[bool], ok_text: str, bad_text: str, unknown_text: str = "View on Grafana") -> str:
        if ok is True:
            return (
                '<span style="display:inline-block;padding:4px 10px;border-radius:999px;'
                'background:#dcfce7;color:#14532d;border:1px solid #86efac;font-size:12px;font-weight:700;line-height:1.2;">'
                f'&#10003; {escape(ok_text)}</span>'
            )
        if ok is False:
            return (
                '<span style="display:inline-block;padding:4px 10px;border-radius:999px;'
                'background:#fee2e2;color:#7f1d1d;border:1px solid #fca5a5;font-size:12px;font-weight:700;line-height:1.2;">'
                f'&#10007; {escape(bad_text)}</span>'
            )
        return (
            '<span style="display:inline-block;padding:4px 10px;border-radius:999px;'
            'background:#f1f5f9;color:#334155;border:1px solid #cbd5e1;font-size:12px;font-weight:700;line-height:1.2;">'
            f'&#9679; {escape(unknown_text)}</span>'
        )

    db_conn_label = (
        f"Healthy ({infra['db_active_connections']}/{infra['db_max_connections']})"
        if infra["db_active_connections"] is not None
        else "Healthy"
    )
    redis_label = (
        f"Healthy ({infra['redis_memory_mb']} MB)"
        if infra["redis_memory_mb"] is not None
        else "Healthy"
    )
    api_err_text = (
        f"{infra['api_5xx_1h']} 5xx (1h)" if infra["api_5xx_1h"] is not None else "Live on Grafana"
    )
    fe_err_pill = _status_pill(
        infra["frontend_errors"] == 0,
        "0 errors",
        _plural(infra["frontend_errors"], "error"),
    )

    # ── Alerts Box ──────────────────────────────────────────────────────────
    if infra["outstanding_alerts"]:
        alert_items = "".join(
            f"""
            <tr>
              <td style="padding:12px 16px;border-bottom:1px solid #fecaca;">
                <table width="100%" cellpadding="0" cellspacing="0" border="0">
                  <tr>
                    <td>
                      <span style="display:inline-block;padding:2px 8px;border-radius:6px;background:{'#b91c1c' if a['severity']=='critical' else '#b45309'};color:#ffffff;font-size:11px;font-weight:700;">{escape(a['severity'].title())}</span>
                      <strong style="font-size:14px;color:#7f1d1d;margin-left:8px;">{escape(a['title'])}</strong>
                    </td>
                    <td align="right" style="font-size:12px;color:#991b1b;white-space:nowrap;">{escape(a['triggered_at_eat'])}</td>
                  </tr>
                </table>
                <div style="font-size:13px;color:#7f1d1d;margin-top:6px;line-height:1.5;">{escape(a['summary'])}</div>
              </td>
            </tr>
            """
            for a in infra["outstanding_alerts"][:5]
        )
        alerts_html = f"""
        <table width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#fef2f2;border:1px solid #f87171;border-radius:10px;overflow:hidden;">
          {alert_items}
        </table>
        """
    else:
        alerts_html = """
        <div style="background:#f0fdf4;border:1px solid #86efac;border-radius:10px;padding:12px 16px;font-size:14px;line-height:1.5;color:#14532d;">
          <strong>&#10003; All Clear:</strong> Zero critical incidents triggered in the last 24 hours.
        </div>
        """

    # ── Actionable Recommendations ──────────────────────────────────────────
    priority_styles = {
        "Critical": ("#b91c1c", "#fef2f2", "#fca5a5", "&#9888;"),
        "Security": ("#6d28d9", "#faf5ff", "#d8b4fe", "&#128274;"),
        "High": ("#9a3412", "#fff7ed", "#fdba74", "&#9889;"),
        "Growth": ("#1d4ed8", "#eff6ff", "#93c5fd", "&#128200;"),
        "Conversion": ("#0369a1", "#f0f9ff", "#7dd3fc", "&#127919;"),
        "Operations": ("#b45309", "#fffbeb", "#fcd34d", "&#9881;"),
        "Marketplace": ("#0f766e", "#f0fdfa", "#5eead4", "&#128172;"),
        "Healthy": ("#15803d", "#f0fdf4", "#86efac", "&#10003;"),
    }
    rec_rows = "".join(
        f"""
        <tr>
          <td style="padding:14px 16px;background:{priority_styles.get(r['priority'], ('#334155','#f8fafc','#cbd5e1','&#8226;'))[1]};border:1px solid {priority_styles.get(r['priority'], ('#334155','#f8fafc','#cbd5e1','&#8226;'))[2]};border-left:4px solid {priority_styles.get(r['priority'], ('#334155','#f8fafc','#cbd5e1','&#8226;'))[0]};border-radius:10px;">
            <div style="font-size:14px;font-weight:700;color:#0f172a;line-height:1.4;">
              <span style="color:{priority_styles.get(r['priority'], ('#334155','#f8fafc','#cbd5e1','&#8226;'))[0]};margin-right:6px;" aria-hidden="true">{priority_styles.get(r['priority'], ('#334155','#f8fafc','#cbd5e1','&#8226;'))[3]}</span>
              <span style="color:{priority_styles.get(r['priority'], ('#334155','#f8fafc','#cbd5e1','&#8226;'))[0]};font-weight:700;margin-right:6px;">{escape(r['priority'])}:</span>
              {escape(r['title'])}
            </div>
            <div style="font-size:13px;color:#1e293b;margin-top:5px;line-height:1.55;">{escape(r['detail'])}</div>
          </td>
        </tr>
        <tr><td height="10"></td></tr>
        """
        for r in report["recommendations"]
    )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="color-scheme" content="light dark" />
  <meta name="supported-color-schemes" content="light dark" />
  <title>{escape(subject)}</title>
  <style>
    :root {{ color-scheme: light dark; }}
    body {{
      margin: 0;
      padding: 0;
      line-height: 1.5;
      text-align: start;
      -webkit-text-size-adjust: 100%;
    }}
    h1, h2, h3, th {{ text-wrap: balance; }}
    p {{ text-wrap: pretty; }}
    a {{ overflow-wrap: break-word; }}
    @media (max-width: 600px) {{
      .outer-pad {{ padding: 12px 8px !important; }}
      .stack-col {{ display: block !important; width: 100% !important; box-sizing: border-box !important; padding: 6px 0 !important; }}
      .inner-pad {{ padding-left: 18px !important; padding-right: 18px !important; }}
      .kpi-val {{ font-size: 26px !important; }}
    }}
    @media (prefers-color-scheme: dark) {{
      body, .email-bg {{ background-color: #0b1120 !important; color: #f8fafc !important; }}
      .report-shell {{ background-color: #111827 !important; border-color: #334155 !important; }}
      .card-surface {{ background-color: #1e293b !important; border-color: #334155 !important; }}
      .subtle-surface {{ background-color: #1e293b !important; border-color: #334155 !important; }}
      .section-title, .kpi-val, .ink-strong {{ color: #f8fafc !important; }}
      .muted-text {{ color: #cbd5e1 !important; }}
      .bar-track {{ background-color: #334155 !important; }}
    }}
    @media (forced-colors: active) {{
      .card-surface, .data-table, .report-shell {{ border: 1px solid CanvasText !important; }}
      .cta-btn {{ border: 2px solid ButtonText !important; }}
    }}
  </style>
</head>
<body class="email-bg" style="margin:0;padding:0;background-color:#f1f5f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#0f172a;line-height:1.5;">
  <table width="100%" cellpadding="0" cellspacing="0" border="0" class="email-bg" style="background-color:#f1f5f9;">
    <tr>
      <td align="center" class="outer-pad" style="padding:28px 14px;">
        <table width="640" cellpadding="0" cellspacing="0" border="0" class="report-shell" style="max-width:640px;width:100%;background:#ffffff;border-radius:16px;overflow:hidden;border:1px solid #cbd5e1;box-shadow:0 4px 20px rgba(15,23,42,0.06);">
          <!-- Top Brand Accent Bar -->
          <tr>
            <td style="height:4px;background:#c2410c;font-size:0;line-height:0;">&nbsp;</td>
          </tr>

          <!-- Clean Editorial Header -->
          <tr>
            <td class="inner-pad" style="padding:26px 28px 20px 28px;border-bottom:1px solid #e2e8f0;">
              <table width="100%" cellpadding="0" cellspacing="0" border="0">
                <tr>
                  <td valign="middle">
                    <table cellpadding="0" cellspacing="0" border="0">
                      <tr>
                        <td valign="middle" style="padding-right:10px;">
                          <img src="https://suqafuran.com/icon1.png" alt="Suqafuran logo" width="32" height="32" style="display:block;border-radius:8px;border:1px solid #e2e8f0;" />
                        </td>
                        <td valign="middle">
                          <div class="ink-strong" style="font-size:15px;font-weight:800;color:#0f172a;letter-spacing:-0.01em;line-height:1.2;">Suqafuran Intelligence</div>
                          <div class="muted-text" style="font-size:12px;color:#475569;line-height:1.3;">Automated Operations Digest</div>
                        </td>
                      </tr>
                    </table>
                  </td>
                  <td align="right" valign="middle">
                    <span style="display:inline-block;padding:5px 12px;border-radius:999px;background:{pill_bg};color:{pill_fg};border:1px solid {pill_border};font-size:12px;font-weight:700;line-height:1.2;white-space:nowrap;">{escape(edition_label)}</span>
                  </td>
                </tr>
              </table>

              <h1 class="section-title" style="margin:20px 0 8px 0;font-size:26px;line-height:1.25;font-weight:800;color:#0f172a;letter-spacing:-0.025em;text-wrap:balance;">{escape(report['title'])}</h1>

              <div class="muted-text" style="font-size:13px;color:#475569;line-height:1.55;">
                <strong class="ink-strong" style="color:#0f172a;">Period:</strong> {escape(win['period_label'])}<br />
                <strong class="ink-strong" style="color:#0f172a;">Generated:</strong> {escape(win['generated_at_eat'])} &nbsp;&bull;&nbsp; <strong class="ink-strong" style="color:#0f172a;">Timezone:</strong> {escape(win['timezone_name'])}
              </div>

              <!-- Executive Takeaway -->
              <p class="subtle-surface" style="margin:16px 0 0 0;padding:12px 16px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;font-size:14px;line-height:1.55;color:#1e293b;">
                {escape(exec_summary)}
              </p>
            </td>
          </tr>

          {partial_banner}

          <!-- 2×2 Spacious Executive KPI Grid -->
          <tr>
            <td class="inner-pad" style="padding:18px 22px 4px 22px;">
              <table width="100%" cellpadding="0" cellspacing="0" border="0">
                <tr>{kpi_row_1}</tr>
                <tr>{kpi_row_2}</tr>
              </table>
            </td>
          </tr>

          {highlight_strip}

          <!-- Geographic Highlights (Full Width, Clean Table + Bar) -->
          {_section_header("Geographic Highlights", "Top visitor cities ranked by session volume")}
          <tr>
            <td class="inner-pad" style="padding:0 28px;">
              <table width="100%" cellpadding="0" cellspacing="0" border="0" class="data-table" style="border:1px solid #cbd5e1;border-radius:10px;overflow:hidden;border-collapse:separate;">
                <thead>
                  <tr style="background:#f1f5f9;">
                    <th scope="col" align="left" style="padding:10px 14px;font-size:12px;font-weight:700;color:#334155;border-bottom:1px solid #cbd5e1;">City &amp; Country</th>
                    <th scope="col" align="right" style="padding:10px 14px;font-size:12px;font-weight:700;color:#334155;border-bottom:1px solid #cbd5e1;">Sessions</th>
                    <th scope="col" align="right" style="padding:10px 14px;font-size:12px;font-weight:700;color:#334155;border-bottom:1px solid #cbd5e1;">Visitors</th>
                    <th scope="col" align="right" style="padding:10px 14px;font-size:12px;font-weight:700;color:#334155;border-bottom:1px solid #cbd5e1;">Share</th>
                  </tr>
                </thead>
                <tbody>{city_rows}</tbody>
              </table>
            </td>
          </tr>

          <!-- Customer Journey Funnel (Full Width) -->
          {_section_header("Customer Journey Funnel", "Session progression from landing through seller contact and registration")}
          <tr>
            <td class="inner-pad" style="padding:0 28px;">
              <table width="100%" cellpadding="0" cellspacing="0" border="0" class="card-surface" style="background:#ffffff;border:1px solid #cbd5e1;border-radius:10px;">
                <tr>
                  <td style="padding:12px 18px;">
                    <table width="100%" cellpadding="0" cellspacing="0" border="0">{funnel_bars}</table>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          {reg_visitors_section}

          <!-- Search Intelligence (Full-Width Clean Stacked Tables) -->
          {_section_header("Search Intelligence & Missing Inventory", f"{_plural(s['total_searches'], 'total search', 'total searches')} • {_plural(s['zero_result_searches'], 'zero-result query', 'zero-result queries')} ({s['zero_result_rate_pct']}%)")}
          <tr>
            <td class="inner-pad" style="padding:0 28px;">
              <div style="font-size:13px;font-weight:700;color:#334155;margin-bottom:8px;">Popular Search Terms</div>
              <table width="100%" cellpadding="0" cellspacing="0" border="0" class="data-table" style="border:1px solid #cbd5e1;border-radius:10px;overflow:hidden;border-collapse:separate;margin-bottom:16px;">
                <thead>
                  <tr style="background:#f1f5f9;">
                    <th scope="col" align="left" style="padding:10px 14px;font-size:12px;font-weight:700;color:#334155;border-bottom:1px solid #cbd5e1;">Search Query</th>
                    <th scope="col" align="right" style="padding:10px 14px;font-size:12px;font-weight:700;color:#334155;border-bottom:1px solid #cbd5e1;">Searches</th>
                    <th scope="col" align="right" style="padding:10px 14px;font-size:12px;font-weight:700;color:#334155;border-bottom:1px solid #cbd5e1;">Avg Results</th>
                  </tr>
                </thead>
                <tbody>{pop_search_rows}</tbody>
              </table>

              <div style="font-size:13px;font-weight:700;color:#9a3412;margin-bottom:8px;">Zero-Result Searches (Unmet Buyer Demand)</div>
              <table width="100%" cellpadding="0" cellspacing="0" border="0" class="data-table" style="border:1px solid #fdba74;border-radius:10px;overflow:hidden;border-collapse:separate;">
                <thead>
                  <tr style="background:#ffedd5;">
                    <th scope="col" align="left" style="padding:10px 14px;font-size:12px;font-weight:700;color:#9a3412;border-bottom:1px solid #fdba74;">Missing Query</th>
                    <th scope="col" align="right" style="padding:10px 14px;font-size:12px;font-weight:700;color:#9a3412;border-bottom:1px solid #fdba74;">Searches</th>
                    <th scope="col" align="right" style="padding:10px 14px;font-size:12px;font-weight:700;color:#9a3412;border-bottom:1px solid #fdba74;">Top Location</th>
                  </tr>
                </thead>
                <tbody>{zero_search_rows}</tbody>
              </table>
            </td>
          </tr>

          <!-- Product, Category & Seller Engagement -->
          {_section_header("Product, Category & Seller Performance", f"{_plural(f['listings_published'], 'listing')} published • {_plural(f['seller_contacts'], 'seller contact')} • {f['buyer_conversion_pct']}% product-to-contact")}
          <tr>
            <td class="inner-pad" style="padding:0 28px;">
              <table width="100%" cellpadding="0" cellspacing="0" border="0" class="data-table" style="border:1px solid #cbd5e1;border-radius:10px;overflow:hidden;border-collapse:separate;">
                <thead>
                  <tr style="background:#f1f5f9;">
                    <th scope="col" align="left" style="padding:10px 14px;font-size:12px;font-weight:700;color:#334155;border-bottom:1px solid #cbd5e1;">Popular Listing</th>
                    <th scope="col" align="left" style="padding:10px 14px;font-size:12px;font-weight:700;color:#334155;border-bottom:1px solid #cbd5e1;">Category</th>
                    <th scope="col" align="right" style="padding:10px 14px;font-size:12px;font-weight:700;color:#334155;border-bottom:1px solid #cbd5e1;">Views</th>
                    <th scope="col" align="right" style="padding:10px 14px;font-size:12px;font-weight:700;color:#334155;border-bottom:1px solid #cbd5e1;">Contacts</th>
                  </tr>
                </thead>
                <tbody>{prod_rows}</tbody>
              </table>
              {seller_block}
            </td>
          </tr>

          <!-- Authentication, OTP & Email Delivery -->
          {_section_header("Authentication, OTP & Email Delivery", "Operational metadata only — zero OTP values, passwords, or reset tokens")}
          <tr>
            <td class="inner-pad" style="padding:0 22px;">
              <table width="100%" cellpadding="0" cellspacing="0" border="0">
                <tr>
                  <td width="50%" valign="top" class="stack-col" style="padding:6px;">
                    <table width="100%" cellpadding="0" cellspacing="0" border="0" class="card-surface" style="background:#ffffff;border:1px solid #cbd5e1;border-radius:10px;">
                      <tr>
                        <td style="padding:16px;">
                          <div class="ink-strong" style="font-size:14px;font-weight:700;color:#0f172a;margin-bottom:10px;">OTP &amp; Password Resets</div>
                          <table width="100%" cellpadding="0" cellspacing="0" border="0" style="font-size:13px;color:#334155;font-variant-numeric:tabular-nums;">
                            <tr><td style="padding:5px 0;">OTP Requested / Dispatched</td><td align="right" style="font-weight:700;color:#0f172a;">{otp['otp_requested']} / {otp['otp_dispatched']}</td></tr>
                            <tr><td style="padding:5px 0;">OTP Delivered / Failed</td><td align="right" style="font-weight:700;">{otp['otp_delivered']} / <span style="color:{'#b91c1c' if otp['otp_delivery_failed'] else '#15803d'};">{otp['otp_delivery_failed']}</span></td></tr>
                            <tr><td style="padding:5px 0;">OTP Verified (Conv.)</td><td align="right" style="font-weight:700;color:#0f172a;">{otp['otp_verified']} ({otp['otp_conversion_pct']}%)</td></tr>
                            <tr><td style="padding:5px 0;">Failed / Expired / Resent</td><td align="right" style="font-weight:700;color:#0f172a;">{otp['otp_verify_failed']} / {otp['otp_expired']} / {otp['otp_resent']}</td></tr>
                            <tr><td style="padding:7px 0 5px 0;border-top:1px solid #e2e8f0;">Resets Req. / Completed</td><td align="right" style="font-weight:700;color:#0f172a;border-top:1px solid #e2e8f0;padding-top:7px;">{otp['reset_requested']} / {otp['reset_completed']} ({otp['reset_success_pct']}%)</td></tr>
                            <tr><td style="padding:5px 0;">Suspicious Reset Flags</td><td align="right" style="font-weight:700;color:{'#b91c1c' if otp['suspicious_reset_accounts'] else '#15803d'};">{otp['suspicious_reset_accounts']}</td></tr>
                          </table>
                        </td>
                      </tr>
                    </table>
                  </td>
                  <td width="50%" valign="top" class="stack-col" style="padding:6px;">
                    <table width="100%" cellpadding="0" cellspacing="0" border="0" class="card-surface" style="background:#ffffff;border:1px solid #cbd5e1;border-radius:10px;">
                      <tr>
                        <td style="padding:16px;">
                          <div class="ink-strong" style="font-size:14px;font-weight:700;color:#0f172a;margin-bottom:10px;">Email Delivery (Resend + SMTP)</div>
                          <table width="100%" cellpadding="0" cellspacing="0" border="0" style="font-size:13px;color:#334155;font-variant-numeric:tabular-nums;">
                            <tr><td style="padding:5px 0;">Sent / Delivered</td><td align="right" style="font-weight:700;color:#0f172a;">{em['total_sent']} / {em['total_delivered']} ({em['delivery_rate_pct']}%)</td></tr>
                            <tr><td style="padding:5px 0;">Bounced / Failed</td><td align="right" style="font-weight:700;color:{'#b91c1c' if (em['total_bounced']+em['total_failed']) else '#15803d'};">{em['total_bounced']} / {em['total_failed']}</td></tr>
                            <tr><td style="padding:5px 0;">Transactional Sent / Deliv.</td><td align="right" style="font-weight:700;color:#0f172a;">{em['transactional']['sent']} / {em['transactional']['delivered']}</td></tr>
                            <tr><td style="padding:5px 0;">Marketing Sent / Deliv.</td><td align="right" style="font-weight:700;color:#0f172a;">{em['marketing']['sent']} / {em['marketing']['delivered']}</td></tr>
                            <tr><td style="padding:7px 0 5px 0;border-top:1px solid #e2e8f0;">Marketing Measured Opens*</td><td align="right" style="font-weight:700;color:#0f172a;border-top:1px solid #e2e8f0;padding-top:7px;">{em['marketing']['measured_opens']} ({em['marketing']['measured_open_rate_pct']}%)</td></tr>
                            <tr><td style="padding:5px 0;">Marketing Measured Clicks</td><td align="right" style="font-weight:700;color:#0f172a;">{em['marketing']['measured_clicks']} ({em['marketing']['measured_click_rate_pct']}%)</td></tr>
                          </table>
                          <div class="muted-text" style="font-size:11px;color:#475569;margin-top:8px;line-height:1.4;">*Measured Opens exclude detected email privacy proxies and link scanners.</div>
                        </td>
                      </tr>
                    </table>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Messaging Statistics (2×2 Spacious Summary) -->
          {_section_header("Messaging Activity", "Metadata only — zero private message content ever inspected")}
          <tr>
            <td class="inner-pad" style="padding:0 28px;">
              <table width="100%" cellpadding="0" cellspacing="0" border="0" class="card-surface" style="background:#ffffff;border:1px solid #cbd5e1;border-radius:10px;">
                <tr>
                  <td width="50%" style="padding:14px 18px;border-right:1px solid #e2e8f0;border-bottom:1px solid #e2e8f0;">
                    <div class="muted-text" style="font-size:12px;font-weight:600;color:#475569;">Messages Sent</div>
                    <div class="ink-strong" style="font-size:22px;font-weight:800;color:#0f172a;margin-top:3px;font-variant-numeric:tabular-nums;">{msg['messages_sent']:,}</div>
                  </td>
                  <td width="50%" style="padding:14px 18px;border-bottom:1px solid #e2e8f0;">
                    <div class="muted-text" style="font-size:12px;font-weight:600;color:#475569;">New Conversations</div>
                    <div class="ink-strong" style="font-size:22px;font-weight:800;color:#0f172a;margin-top:3px;font-variant-numeric:tabular-nums;">{msg['conversations_started']:,}</div>
                  </td>
                </tr>
                <tr>
                  <td width="50%" style="padding:14px 18px;border-right:1px solid #e2e8f0;">
                    <div class="muted-text" style="font-size:12px;font-weight:600;color:#475569;">Buyer vs. Seller Messages</div>
                    <div class="ink-strong" style="font-size:22px;font-weight:800;color:#0f172a;margin-top:3px;font-variant-numeric:tabular-nums;">{msg['buyer_to_seller']:,} / {msg['seller_to_buyer']:,}</div>
                  </td>
                  <td width="50%" style="padding:14px 18px;">
                    <div class="muted-text" style="font-size:12px;font-weight:600;color:#475569;">Average Seller Reply Time</div>
                    <div class="ink-strong" style="font-size:22px;font-weight:800;color:#0f172a;margin-top:3px;font-variant-numeric:tabular-nums;">{msg['avg_response_minutes']} min</div>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Technical Health & Critical Alerts (Clean 2×2 Status Grid) -->
          {_section_header("Infrastructure Health & Critical Alerts", "Live system health checks and 24-hour incident log")}
          <tr>
            <td class="inner-pad" style="padding:0 28px;">
              <table width="100%" cellpadding="0" cellspacing="0" border="0" class="card-surface" style="background:#ffffff;border:1px solid #cbd5e1;border-radius:10px;margin-bottom:14px;">
                <tr>
                  <td width="50%" style="padding:12px 16px;border-right:1px solid #e2e8f0;border-bottom:1px solid #e2e8f0;">
                    <div class="muted-text" style="font-size:12px;font-weight:600;color:#475569;margin-bottom:6px;">PostgreSQL Database</div>
                    {_status_pill(infra['database_ok'], db_conn_label, 'Degraded')}
                  </td>
                  <td width="50%" style="padding:12px 16px;border-bottom:1px solid #e2e8f0;">
                    <div class="muted-text" style="font-size:12px;font-weight:600;color:#475569;margin-bottom:6px;">Redis Cache &amp; Broker</div>
                    {_status_pill(infra['redis_ok'], redis_label, 'Disconnected')}
                  </td>
                </tr>
                <tr>
                  <td width="50%" style="padding:12px 16px;border-right:1px solid #e2e8f0;">
                    <div class="muted-text" style="font-size:12px;font-weight:600;color:#475569;margin-bottom:6px;">Backend API</div>
                    {_status_pill(infra['api_up'], 'Online', 'Down', api_err_text)}
                  </td>
                  <td width="50%" style="padding:12px 16px;">
                    <div class="muted-text" style="font-size:12px;font-weight:600;color:#475569;margin-bottom:6px;">Frontend Errors</div>
                    {fe_err_pill}
                  </td>
                </tr>
              </table>
              {alerts_html}
            </td>
          </tr>

          <!-- Actionable Recommendations -->
          {_section_header("Actionable Recommendations", "Prioritized next steps grounded strictly in this period's telemetry")}
          <tr>
            <td class="inner-pad" style="padding:0 28px;">
              <table width="100%" cellpadding="0" cellspacing="0" border="0">
                {rec_rows}
              </table>
            </td>
          </tr>

          <!-- Grafana CTA -->
          <tr>
            <td align="center" class="inner-pad" style="padding:22px 28px 28px 28px;">
              <a href="{escape(g_url)}" class="cta-btn" style="display:inline-block;background:#c2410c;color:#ffffff;text-decoration:none;font-size:15px;font-weight:700;padding:14px 28px;border-radius:10px;line-height:1.2;">
                Open Live Grafana Dashboards &rarr;
              </a>
              <div class="muted-text" style="font-size:13px;color:#475569;margin-top:12px;line-height:1.5;">
                Monitoring Portal: <a href="{escape(g_url)}" style="color:#c2410c;font-weight:600;text-decoration:underline;">{escape(g_url)}</a>
              </div>
            </td>
          </tr>

          <!-- Clean Compliance Footer -->
          <tr>
            <td class="subtle-surface inner-pad" style="background:#f8fafc;border-top:1px solid #e2e8f0;padding:18px 28px;text-align:center;">
              <div class="muted-text" style="font-size:12px;color:#475569;line-height:1.6;">
                <strong class="ink-strong" style="color:#0f172a;">Suqafuran Automated Intelligence</strong> &bull; Scheduled in Africa/Nairobi (EAT) &bull; Delivered via Resend with SMTP Fallback<br />
                Contains operational analytics metadata only. OTP codes, passwords, reset tokens, and private message contents are never included.
              </div>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

    return subject, html


def _sanitized_metrics_snapshot(report: Dict[str, Any]) -> Dict[str, Any]:
    """Store concise, non-sensitive metrics summary in analytics_report_history."""
    return {
        "report_type": report["report_type"],
        "period_label": report["window"]["period_label"],
        "is_partial_period": report["window"]["is_partial_period"],
        "unique_visitors": report["visitors"]["unique_visitors"],
        "total_sessions": report["visitors"]["total_sessions"],
        "registered_visitors": report["visitors"]["registered_visitors"],
        "anonymous_visitors": report["visitors"]["anonymous_visitors"],
        "total_searches": report["search"]["total_searches"],
        "zero_result_searches": report["search"]["zero_result_searches"],
        "new_registrations": report["funnel"]["new_registrations"],
        "seller_signups": report["funnel"]["seller_signups"],
        "otp_requested": report["otp"]["otp_requested"],
        "otp_delivery_failed": report["otp"]["otp_delivery_failed"],
        "reset_requested": report["otp"]["reset_requested"],
        "email_sent": report["email"]["total_sent"],
        "email_delivered": report["email"]["total_delivered"],
        "messages_sent": report["messaging"]["messages_sent"],
        "outstanding_alerts": len(report["infrastructure"]["outstanding_alerts"]),
    }


def generate_and_send_report(
    db: Session,
    report_type: str,
    *,
    trigger_source: str = "scheduled",
    force: bool = False,
    now_utc: Optional[datetime] = None,
    recipients_override: Optional[List[str]] = None,
    cc_override: Optional[List[str]] = None,
    max_attempts: int = 3,
    retry_delay_seconds: float = 2.0,
) -> Dict[str, Any]:
    """Generate a real-data intelligence report and dispatch via Resend (+ SMTP fallback) with deduplication & retries."""
    rt = report_type.strip().lower()
    if rt not in VALID_REPORT_TYPES:
        raise ValueError(f"Invalid report_type '{report_type}'. Must be one of: morning, midday, evening.")

    ensure_default_schedules(db)
    schedule = db.get(AnalyticsReportSchedule, rt)
    if schedule is None:
        raise RuntimeError(f"Schedule missing for report_type={rt}")

    if trigger_source == "scheduled" and not schedule.enabled and not force:
        return {"status": "disabled", "report_type": rt}

    ref_utc = now_utc or datetime.now(timezone.utc)
    report = collect_report_data(
        db,
        rt,
        now_utc=ref_utc,
        include_registered_names=schedule.include_registered_names,
        grafana_base_url=schedule.grafana_base_url,
    )
    subject, html_body = render_intelligence_report_html(report)
    report_date_eat = report["window"]["report_date_eat"]

    # Deduplication key: scheduled dispatches are strictly once per (report_type, EAT date)
    if trigger_source == "scheduled" and not force:
        dedup_key = f"{rt}:{report_date_eat}"
        existing = db.exec(
            select(AnalyticsReportHistory).where(
                AnalyticsReportHistory.dedup_key == dedup_key,
                AnalyticsReportHistory.status == "sent",
            )
        ).first()
        if existing:
            logger.info(f"[IntelligenceReport] Skipping duplicate scheduled dispatch for {dedup_key}")
            return {
                "status": "skipped_duplicate",
                "report_type": rt,
                "dedup_key": dedup_key,
                "existing_history_id": existing.id,
            }
    else:
        dedup_key = f"{trigger_source}:{rt}:{report_date_eat}:{uuid4().hex[:10]}"

    recipients = _parse_email_list(recipients_override) if recipients_override else _parse_email_list(schedule.recipients)
    if not recipients:
        recipients = _default_recipients()
    cc_list = _parse_email_list(cc_override) if cc_override is not None else _parse_email_list(schedule.cc_recipients)

    # Reuse failed scheduled row on retry or create a fresh history record
    history = db.exec(
        select(AnalyticsReportHistory).where(AnalyticsReportHistory.dedup_key == dedup_key)
    ).first()
    if history is None:
        history = AnalyticsReportHistory(
            dedup_key=dedup_key,
            report_type=rt,
            trigger_source=trigger_source,
            report_date_eat=report_date_eat,
            timezone_name=report["window"]["timezone_name"],
            period_start_utc=report["window"]["period_start_utc"],
            period_end_utc=report["window"]["period_end_utc"],
            is_partial_period=report["window"]["is_partial_period"],
            subject=subject[:240],
            recipients=recipients,
            cc_recipients=cc_list,
            status="generating",
            metrics_snapshot=_sanitized_metrics_snapshot(report),
            generated_at=datetime.now(timezone.utc),
        )
        db.add(history)
        db.commit()
        db.refresh(history)
    else:
        history.subject = subject[:240]
        history.recipients = recipients
        history.cc_recipients = cc_list
        history.status = "generating"
        history.metrics_snapshot = _sanitized_metrics_snapshot(report)
        history.generated_at = datetime.now(timezone.utc)
        db.add(history)
        db.commit()

    # Dispatch to all configured recipients (primary gets CC list; additional recipients receive individual copies)
    all_success = True
    providers_used: List[str] = []
    message_ids: List[str] = []
    errors: List[str] = []
    total_attempts = 0

    for idx, recipient in enumerate(recipients):
        rcpt_cc = cc_list if idx == 0 else None
        sent_ok = False
        last_err = None
        last_provider = "None"
        last_msg_id = None

        for attempt in range(1, max(1, max_attempts) + 1):
            total_attempts += 1
            try:
                ok, provider, reason = email_dispatcher.dispatch(
                    to_email=recipient,
                    subject=subject,
                    html_content=html_body,
                    preferred_provider="resend",
                    cc=rcpt_cc,
                )
                last_provider = provider
                last_msg_id = getattr(email_dispatcher, "last_message_id", None)
                if ok:
                    sent_ok = True
                    break
                last_err = reason or "Unknown delivery error"
            except Exception as exc:
                last_err = str(exc)

            if attempt < max_attempts and retry_delay_seconds > 0:
                time.sleep(retry_delay_seconds)

        if sent_ok:
            providers_used.append(last_provider)
            if last_msg_id:
                message_ids.append(str(last_msg_id))
            try:
                record_email_event(
                    event_type="sent",
                    email_type=f"intelligence_report_{rt}",
                    email_subject=subject[:240],
                    provider=last_provider.lower(),
                    provider_message_id=last_msg_id,
                    recipient_email=recipient,
                    db=db,
                )
            except Exception:
                pass
        else:
            all_success = False
            errors.append(f"{recipient}: {last_err}")
            try:
                record_email_event(
                    event_type="failed",
                    email_type=f"intelligence_report_{rt}",
                    email_subject=subject[:240],
                    provider=last_provider.lower(),
                    recipient_email=recipient,
                    failure_reason=str(last_err)[:190],
                    db=db,
                )
            except Exception:
                pass

    history.attempt_count = total_attempts
    history.provider_used = ",".join(dict.fromkeys(providers_used)) if providers_used else None
    history.provider_message_id = ",".join(message_ids)[:128] if message_ids else None
    if all_success:
        history.status = "sent"
        history.dispatched_at = datetime.now(timezone.utc)
        history.error_message = None
    else:
        history.status = "failed"
        history.error_message = " | ".join(errors)[:2000]

    db.add(history)
    db.commit()
    db.refresh(history)

    return {
        "status": history.status,
        "history_id": history.id,
        "dedup_key": history.dedup_key,
        "report_type": rt,
        "report_date_eat": report_date_eat,
        "subject": subject,
        "recipients": recipients,
        "cc_recipients": cc_list,
        "provider_used": history.provider_used,
        "provider_message_id": history.provider_message_id,
        "attempt_count": history.attempt_count,
        "error_message": history.error_message,
        "generated_at": history.generated_at.isoformat() if history.generated_at else None,
        "dispatched_at": history.dispatched_at.isoformat() if history.dispatched_at else None,
    }


def dispatch_due_scheduled_reports(
    db: Session,
    *,
    now_utc: Optional[datetime] = None,
    grace_window_minutes: int = 45,
) -> List[Dict[str, Any]]:
    """Timezone-aware Africa/Nairobi (EAT) scheduler dispatcher called periodically by Celery Beat.

    Checks each enabled schedule against current local EAT time. If local time is within
    [scheduled_time, scheduled_time + grace_window_minutes], dispatches once-per-day using
    idempotent dedup_key `{report_type}:{YYYY-MM-DD_EAT}`.
    """
    schedules = ensure_default_schedules(db)
    ref_utc = now_utc or datetime.now(timezone.utc)
    if ref_utc.tzinfo is None:
        ref_utc = ref_utc.replace(tzinfo=timezone.utc)

    results: List[Dict[str, Any]] = []
    for sched in schedules:
        if not sched.enabled:
            continue
        tz = ZoneInfo(sched.timezone_name or EAT_TZ_NAME)
        now_local = ref_utc.astimezone(tz)
        target_local = now_local.replace(
            hour=int(sched.schedule_hour_eat),
            minute=int(sched.schedule_minute_eat),
            second=0,
            microsecond=0,
        )
        delta_minutes = (now_local - target_local).total_seconds() / 60.0
        if 0.0 <= delta_minutes <= float(grace_window_minutes):
            res = generate_and_send_report(
                db,
                sched.report_type,
                trigger_source="scheduled",
                force=False,
                now_utc=ref_utc,
            )
            results.append(res)
    return results
