"""FastAPI router for Suqafuran Real-Time Visitor Intelligence & Analytics."""

import asyncio
import json
import logging
from datetime import date, datetime, timezone
from typing import Any, List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.api import deps
from app.models.user import User
from app.modules.analytics.communications import (
    process_resend_webhook_payload,
    verify_resend_webhook_signature,
)
from app.modules.analytics.critical_alerts import evaluate_and_dispatch_critical_alerts
from app.modules.analytics.extended_repository import extended_analytics_repository
from app.modules.analytics.growth_repository import (
    get_buyer_funnel_summary,
    get_executive_growth_overview,
    get_inventory_liquidity_summary,
    get_marketing_attribution_summary,
    get_retention_churn_summary,
    get_seller_activation_summary,
    get_seller_drilldown,
    get_traffic_quality_summary,
    get_transactions_revenue_summary,
    import_campaign_spend,
    record_audit_access,
    upsert_marketing_campaign,
)
from app.modules.analytics.models import (
    AnalyticsCriticalAlertLog,
    AnalyticsReportHistory,
    AnalyticsReportSchedule,
)
from app.modules.analytics.permissions import (
    require_analytics_admin,
    require_communications_admin,
    require_identity_admin,
    require_security_admin,
)
from app.modules.analytics.reporting import (
    VALID_REPORT_TYPES,
    _parse_email_list,
    collect_report_data,
    ensure_default_schedules,
    generate_and_send_report,
    render_intelligence_report_html,
)
from app.modules.analytics.schemas import AnalyticsBatchIn, AnalyticsEventIn, IngestResponse
from app.modules.analytics.service import visitor_analytics_service
from app.modules.analytics.session_manager import CHANNEL_LIVE_STREAM, session_manager

logger = logging.getLogger(__name__)
router = APIRouter()


# ─── Public / Authenticated Event Ingestion (Rate-Limited, Non-Blocking) ────

@router.post("/events", response_model=IngestResponse)
@deps.limiter.limit("120/minute")
async def ingest_single_event(
    request: Request,
    payload: AnalyticsEventIn,
    background_tasks: BackgroundTasks,
    current_user: Optional[User] = Depends(deps.get_current_user_optional),
) -> Any:
    """Ingest a single standardized analytics event (Web, Android, or iOS)."""
    return visitor_analytics_service.ingest(
        [payload],
        request=request,
        background_tasks=background_tasks,
        authenticated_user_id=current_user.id if current_user else None,
    )


@router.post("/batch", response_model=IngestResponse)
@deps.limiter.limit("60/minute")
async def ingest_event_batch(
    request: Request,
    payload: AnalyticsBatchIn,
    background_tasks: BackgroundTasks,
    current_user: Optional[User] = Depends(deps.get_current_user_optional),
) -> Any:
    """Ingest a batch of up to 50 standardized analytics events (idempotent)."""
    return visitor_analytics_service.ingest(
        payload.events,
        request=request,
        background_tasks=background_tasks,
        authenticated_user_id=current_user.id if current_user else None,
    )


# ─── Administrator-Only Real-Time & Intelligence Endpoints ──────────────────

@router.get("/live")
async def get_live_visitors(
    window_seconds: int = Query(default=300, ge=60, le=3600),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    """Live active visitors, sessions, platform/country breakdown, and anonymized activity feed."""
    return visitor_analytics_service.get_live(window_seconds=window_seconds)


@router.websocket("/live/ws")
async def live_activity_websocket(
    websocket: WebSocket,
    token: Optional[str] = Query(default=None),
):
    """Administrator-only real-time anonymized visitor activity WebSocket stream."""
    from app.api.api_v1.endpoints.notifications_ws import verify_token_get_user

    user = verify_token_get_user(token) if token else None
    if not user or not user.is_active or not user.is_admin:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await websocket.accept()
    # Immediately send current live snapshot so the admin UI renders instantly
    await websocket.send_json({"type": "snapshot", "data": session_manager.get_live_snapshot()})

    pubsub = None
    try:
        r = session_manager._ensure_redis()
        if r is not None:
            pubsub = r.pubsub(ignore_subscribe_messages=True)
            pubsub.subscribe(CHANNEL_LIVE_STREAM)

        while True:
            if pubsub is not None:
                msg = pubsub.get_message(timeout=0.5)
                if msg and msg.get("type") == "message":
                    try:
                        item = json.loads(msg["data"])
                        await websocket.send_json({"type": "event", "data": item})
                    except Exception:
                        pass
            await asyncio.sleep(0.5)
    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.debug(f"[VisitorIntelligence] Live WS closed: {e}")
    finally:
        if pubsub is not None:
            try:
                pubsub.close()
            except Exception:
                pass


@router.get("/overview")
async def get_analytics_overview(
    hours: int = Query(default=24, ge=1, le=8760),
    platform: Optional[str] = Query(default=None, pattern="^(web|android|ios)$"),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    return visitor_analytics_service.get_overview(db, hours=hours, platform=platform)


@router.get("/geo")
async def get_geographic_intelligence(
    hours: int = Query(default=168, ge=1, le=8760),
    platform: Optional[str] = Query(default=None, pattern="^(web|android|ios)$"),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    return visitor_analytics_service.get_geo(db, hours=hours, platform=platform)


@router.get("/searches")
async def get_search_intelligence(
    hours: int = Query(default=168, ge=1, le=8760),
    category: Optional[str] = Query(default=None, max_length=100),
    country: Optional[str] = Query(default=None, max_length=64),
    platform: Optional[str] = Query(default=None, pattern="^(web|android|ios)$"),
    limit: int = Query(default=30, ge=5, le=100),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    return visitor_analytics_service.get_searches(
        db, hours=hours, category=category, country=country, platform=platform, limit=limit
    )


@router.get("/funnel")
async def get_customer_journey_funnel(
    hours: int = Query(default=168, ge=1, le=8760),
    platform: Optional[str] = Query(default=None, pattern="^(web|android|ios)$"),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    return visitor_analytics_service.get_funnel(db, hours=hours, platform=platform)


@router.get("/products")
async def get_product_intelligence(
    hours: int = Query(default=168, ge=1, le=8760),
    limit: int = Query(default=25, ge=5, le=100),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    return visitor_analytics_service.get_products(db, hours=hours, limit=limit)


@router.get("/sellers")
async def get_seller_intelligence(
    hours: int = Query(default=168, ge=1, le=8760),
    limit: int = Query(default=25, ge=5, le=100),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    return visitor_analytics_service.get_sellers(db, hours=hours, limit=limit)


@router.get("/acquisition")
async def get_acquisition_intelligence(
    hours: int = Query(default=168, ge=1, le=8760),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    return visitor_analytics_service.get_acquisition(db, hours=hours)


@router.get("/retention")
async def get_retention_cohorts(
    days: int = Query(default=30, ge=7, le=180),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    return visitor_analytics_service.get_retention(db, days=days)


@router.delete("/privacy/user/{user_id}")
async def anonymize_user_analytics(
    user_id: int,
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    """Anonymize analytics records for a deleted user account (privacy/GDPR compliance)."""
    result = visitor_analytics_service.anonymize_user(db, user_id=user_id)
    return {"status": "anonymized", "user_id": user_id, **result}


# ─── Extended Identity, OTP, Password Reset, Email, Messaging & City Endpoints ─

@router.get("/visitors/live")
async def get_registered_and_anonymous_live_visitors(
    hours: int = Query(default=24, ge=1, le=720),
    visitor_type: Optional[str] = Query(default=None, pattern="^(registered|anonymous)$"),
    account_type: Optional[str] = Query(default=None, pattern="^(buyer|seller|agent|admin|anonymous)$"),
    country: Optional[str] = Query(default=None, max_length=64),
    city: Optional[str] = Query(default=None, max_length=64),
    device_type: Optional[str] = Query(default=None, pattern="^(mobile|tablet|desktop|unknown)$"),
    platform: Optional[str] = Query(default=None, pattern="^(web|android|ios)$"),
    limit: int = Query(default=50, ge=5, le=200),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_identity_admin),
) -> Any:
    """Admin-only filterable live visitor table resolving registered names from the user DB (audited)."""
    return extended_analytics_repository.get_live_visitors_table(
        db,
        hours=hours,
        visitor_type=visitor_type,
        account_type=account_type,
        country=country,
        city=city,
        device_type=device_type,
        platform=platform,
        limit=limit,
    )


@router.get("/visitors/{visitor_key}/profile")
async def get_visitor_profile(
    visitor_key: str,
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_identity_admin),
) -> Any:
    """Authorized visitor activity profile by user_id or anonymous_id (audited, zero private message content)."""
    return extended_analytics_repository.get_visitor_activity_profile(db, visitor_key=visitor_key)


@router.get("/otp")
async def get_otp_intelligence(
    hours: int = Query(default=168, ge=1, le=8760),
    purpose: Optional[str] = Query(default=None, max_length=32),
    channel: Optional[str] = Query(default=None, pattern="^(email|sms)$"),
    platform: Optional[str] = Query(default=None, pattern="^(web|android|ios)$"),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_security_admin),
) -> Any:
    """Dedicated OTP & account verification monitoring (metadata only, zero OTP values, audited)."""
    return extended_analytics_repository.get_otp_intelligence(
        db, hours=hours, purpose=purpose, channel=channel, platform=platform
    )


@router.get("/password-resets")
async def get_password_reset_intelligence(
    hours: int = Query(default=168, ge=1, le=8760),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_security_admin),
) -> Any:
    """Dedicated password reset monitoring & suspicious activity flags (zero tokens, audited)."""
    return extended_analytics_repository.get_password_reset_intelligence(db, hours=hours)


@router.get("/emails/transactional")
async def get_transactional_email_intelligence(
    hours: int = Query(default=168, ge=1, le=8760),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_communications_admin),
) -> Any:
    """Transactional email delivery, bounce, and scanner-filtered measured engagement report (audited)."""
    return extended_analytics_repository.get_transactional_email_intelligence(db, hours=hours)


@router.get("/emails/campaigns")
async def get_marketing_email_intelligence(
    hours: int = Query(default=720, ge=1, le=8760),
    campaign_id: Optional[str] = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=5, le=200),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_communications_admin),
) -> Any:
    """Marketing email campaign performance & restricted individual recipient engagement report (audited)."""
    return extended_analytics_repository.get_marketing_campaigns_intelligence(
        db, hours=hours, campaign_id=campaign_id, limit=limit
    )


@router.post("/webhooks/resend")
async def receive_resend_webhook(
    request: Request,
    db: Session = Depends(deps.get_db),
) -> Any:
    """Verified Svix-signed Resend delivery/bounce/open/click webhook receiver (deduplicated)."""
    raw_body = await request.body()
    svix_id = request.headers.get("svix-id")
    svix_ts = request.headers.get("svix-timestamp")
    svix_sig = request.headers.get("svix-signature")

    if not verify_resend_webhook_signature(
        raw_body,
        svix_id=svix_id,
        svix_timestamp=svix_ts,
        svix_signature=svix_sig,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing Resend webhook signature",
        )

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON payload")

    return process_resend_webhook_payload(db, payload, svix_id=svix_id)


@router.get("/messaging")
async def get_messaging_intelligence(
    hours: int = Query(default=168, ge=1, le=8760),
    country: Optional[str] = Query(default=None, max_length=64),
    city: Optional[str] = Query(default=None, max_length=64),
    platform: Optional[str] = Query(default=None, pattern="^(web|android|ios)$"),
    limit: int = Query(default=40, ge=5, le=100),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_communications_admin),
) -> Any:
    """Metadata-only messaging intelligence & communication relationships (zero message content, audited)."""
    return extended_analytics_repository.get_messaging_intelligence(
        db, hours=hours, country=country, city=city, platform=platform, limit=limit
    )


@router.get("/messaging/conversations/{conversation_id}")
async def get_conversation_metadata(
    conversation_id: int,
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_communications_admin),
) -> Any:
    """Metadata-only activity timeline for a conversation (zero private message text, audited)."""
    return extended_analytics_repository.get_conversation_metadata_timeline(
        db, conversation_id=conversation_id
    )


@router.get("/cities")
async def get_city_level_intelligence(
    hours: int = Query(default=168, ge=1, le=8760),
    country: Optional[str] = Query(default=None, max_length=64),
    city: Optional[str] = Query(default=None, max_length=64),
    platform: Optional[str] = Query(default=None, pattern="^(web|android|ios)$"),
    account_type: Optional[str] = Query(default=None, pattern="^(buyer|seller|agent|admin|anonymous)$"),
    limit: int = Query(default=40, ge=5, le=100),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    """City-level geographic intelligence across visitors, searches, products, conversion, messaging & campaigns."""
    return extended_analytics_repository.get_city_intelligence(
        db,
        hours=hours,
        country=country,
        city=city,
        platform=platform,
        account_type=account_type,
        limit=limit,
    )


# ─── Automated Scheduled Intelligence Reports & Critical Alert Admin APIs ────

class ReportScheduleUpdateIn(BaseModel):
    enabled: Optional[bool] = None
    title: Optional[str] = Field(default=None, max_length=160)
    schedule_hour_eat: Optional[int] = Field(default=None, ge=0, le=23)
    schedule_minute_eat: Optional[int] = Field(default=None, ge=0, le=59)
    timezone_name: Optional[str] = Field(default=None, max_length=64)
    recipients: Optional[List[str]] = None
    cc_recipients: Optional[List[str]] = None
    include_registered_names: Optional[bool] = None
    grafana_base_url: Optional[str] = Field(default=None, max_length=255)


class ManualReportSendIn(BaseModel):
    recipients: Optional[List[str]] = None
    cc_recipients: Optional[List[str]] = None
    force: bool = True


def _serialize_schedule(s: AnalyticsReportSchedule) -> dict:
    return {
        "report_type": s.report_type,
        "title": s.title,
        "enabled": s.enabled,
        "schedule_hour_eat": s.schedule_hour_eat,
        "schedule_minute_eat": s.schedule_minute_eat,
        "schedule_time_label": f"{s.schedule_hour_eat:02d}:{s.schedule_minute_eat:02d} EAT",
        "timezone_name": s.timezone_name,
        "recipients": s.recipients or [],
        "cc_recipients": s.cc_recipients or [],
        "include_registered_names": s.include_registered_names,
        "grafana_base_url": s.grafana_base_url,
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
    }


@router.get("/reports/schedules")
async def list_report_schedules(
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    """List Morning (07:00 EAT), Midday (12:00 EAT), and Evening (17:00 EAT) report schedules."""
    schedules = ensure_default_schedules(db)
    return {"schedules": [_serialize_schedule(s) for s in schedules]}


@router.put("/reports/schedules/{report_type}")
async def update_report_schedule(
    report_type: str,
    payload: ReportScheduleUpdateIn,
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    """Enable, disable, reschedule (EAT), or update recipients & CC for an automated report."""
    rt = report_type.strip().lower()
    if rt not in VALID_REPORT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="report_type must be one of: morning, midday, evening",
        )
    ensure_default_schedules(db)
    sched = db.get(AnalyticsReportSchedule, rt)
    if sched is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found")

    if payload.enabled is not None:
        sched.enabled = payload.enabled
    if payload.title is not None:
        sched.title = payload.title.strip() or sched.title
    if payload.schedule_hour_eat is not None:
        sched.schedule_hour_eat = payload.schedule_hour_eat
    if payload.schedule_minute_eat is not None:
        sched.schedule_minute_eat = payload.schedule_minute_eat
    if payload.timezone_name is not None:
        from zoneinfo import ZoneInfo

        try:
            ZoneInfo(payload.timezone_name)
        except Exception:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid IANA timezone_name")
        sched.timezone_name = payload.timezone_name
    if payload.recipients is not None:
        clean_r = _parse_email_list(payload.recipients)
        if not clean_r:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="At least one valid recipient email is required")
        sched.recipients = clean_r
    if payload.cc_recipients is not None:
        sched.cc_recipients = _parse_email_list(payload.cc_recipients)
    if payload.include_registered_names is not None:
        sched.include_registered_names = payload.include_registered_names
    if payload.grafana_base_url is not None:
        sched.grafana_base_url = payload.grafana_base_url.strip().rstrip("/") or sched.grafana_base_url

    sched.updated_at = datetime.now(timezone.utc)
    db.add(sched)
    db.commit()
    db.refresh(sched)
    return _serialize_schedule(sched)


@router.get("/reports/history")
async def get_report_dispatch_history(
    report_type: Optional[str] = Query(default=None, pattern="^(morning|midday|evening)$"),
    status_filter: Optional[str] = Query(default=None, pattern="^(generating|sent|failed|skipped_duplicate)$"),
    limit: int = Query(default=30, ge=1, le=200),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    """View generated & dispatched automated report history, delivery statuses, and failures."""
    stmt = select(AnalyticsReportHistory).order_by(AnalyticsReportHistory.generated_at.desc())
    if report_type:
        stmt = stmt.where(AnalyticsReportHistory.report_type == report_type)
    if status_filter:
        stmt = stmt.where(AnalyticsReportHistory.status == status_filter)
    rows = db.exec(stmt.limit(limit)).all()
    return {
        "items": [
            {
                "id": r.id,
                "dedup_key": r.dedup_key,
                "report_type": r.report_type,
                "trigger_source": r.trigger_source,
                "report_date_eat": r.report_date_eat,
                "timezone_name": r.timezone_name,
                "is_partial_period": r.is_partial_period,
                "subject": r.subject,
                "recipients": r.recipients,
                "cc_recipients": r.cc_recipients,
                "status": r.status,
                "provider_used": r.provider_used,
                "provider_message_id": r.provider_message_id,
                "attempt_count": r.attempt_count,
                "error_message": r.error_message,
                "metrics_snapshot": r.metrics_snapshot,
                "generated_at": r.generated_at.isoformat() if r.generated_at else None,
                "dispatched_at": r.dispatched_at.isoformat() if r.dispatched_at else None,
            }
            for r in rows
        ]
    }


@router.get("/reports/preview/{report_type}", response_class=HTMLResponse)
async def preview_intelligence_report(
    report_type: str,
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> HTMLResponse:
    """Render live HTML preview of Morning, Midday, or Evening intelligence email."""
    rt = report_type.strip().lower()
    if rt not in VALID_REPORT_TYPES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid report_type")
    ensure_default_schedules(db)
    sched = db.get(AnalyticsReportSchedule, rt)
    report = collect_report_data(
        db,
        rt,
        include_registered_names=sched.include_registered_names if sched else True,
        grafana_base_url=sched.grafana_base_url if sched else None,
    )
    _, html_body = render_intelligence_report_html(report)
    return HTMLResponse(content=html_body)


@router.post("/reports/send/{report_type}")
async def send_intelligence_report_now(
    report_type: str,
    payload: Optional[ManualReportSendIn] = None,
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    """Immediately generate and dispatch a real-data intelligence email via Resend (+ SMTP fallback)."""
    rt = report_type.strip().lower()
    if rt not in VALID_REPORT_TYPES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid report_type")
    body = payload or ManualReportSendIn()
    return generate_and_send_report(
        db,
        rt,
        trigger_source="manual",
        force=body.force,
        recipients_override=body.recipients,
        cc_override=body.cc_recipients,
    )


@router.get("/alerts/history")
async def get_critical_alerts_history(
    limit: int = Query(default=30, ge=1, le=200),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    """List immediate event-driven critical alert notifications and cooldown suppressions."""
    rows = db.exec(
        select(AnalyticsCriticalAlertLog)
        .order_by(AnalyticsCriticalAlertLog.triggered_at.desc())
        .limit(limit)
    ).all()
    return {
        "items": [
            {
                "id": a.id,
                "alert_key": a.alert_key,
                "alert_type": a.alert_type,
                "severity": a.severity,
                "title": a.title,
                "summary": a.summary,
                "metric_snapshot": a.metric_snapshot,
                "recipients": a.recipients,
                "cc_recipients": a.cc_recipients,
                "status": a.status,
                "provider_used": a.provider_used,
                "error_message": a.error_message,
                "triggered_at": a.triggered_at.isoformat() if a.triggered_at else None,
                "dispatched_at": a.dispatched_at.isoformat() if a.dispatched_at else None,
            }
            for a in rows
        ]
    }


@router.post("/alerts/evaluate")
async def trigger_critical_alert_evaluation(
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    """Evaluate all immediate critical alert conditions on demand."""
    results = evaluate_and_dispatch_critical_alerts(db)
    return {"evaluated": True, "dispatched_count": len(results), "results": results}


# ─── Marketing Dash & Business Growth Analytics Endpoints ─────────────────────


class MarketingCampaignUpsertIn(BaseModel):
    campaign_id: str = Field(..., min_length=2, max_length=120)
    name: str = Field(..., min_length=2, max_length=200)
    objective: Optional[str] = Field(default=None, max_length=120)
    owner_name: Optional[str] = Field(default=None, max_length=120)
    channel: str = Field(default="paid_social", max_length=48)
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    budget: Optional[float] = Field(default=None, ge=0)
    currency: str = Field(default="KES", max_length=8)
    target_audience: Optional[str] = Field(default=None, max_length=200)
    target_registrations: Optional[int] = Field(default=None, ge=0)
    target_activated_sellers: Optional[int] = Field(default=None, ge=0)
    status: str = Field(default="active", max_length=24)


class CampaignSpendImportIn(BaseModel):
    spend_date: date
    amount: float = Field(..., ge=0)
    currency: str = Field(default="KES", max_length=8)
    source_type: str = Field(default="manual_import", max_length=32)
    notes: Optional[str] = Field(default=None, max_length=300)


@router.get("/growth/overview")
async def get_growth_overview(
    days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    """Executive Growth Overview combining acquisition, seller activation, buyer funnel, revenue, retention, and traffic quality."""
    return get_executive_growth_overview(db, days=days)


@router.get("/growth/attribution")
async def get_growth_attribution(
    days: int = Query(default=30, ge=1, le=365),
    campaign_id: Optional[str] = Query(default=None, max_length=120),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    """Marketing attribution, campaign spend, CAC, and ROAS (returns None when spend data is unavailable)."""
    return get_marketing_attribution_summary(db, days=days, campaign_id=campaign_id)


@router.post("/growth/campaigns")
async def upsert_growth_campaign(
    payload: MarketingCampaignUpsertIn,
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    """Create or update a marketing campaign for budget, targets, and attribution tracking."""
    row = upsert_marketing_campaign(db, payload.model_dump())
    return {
        "campaign_id": row.campaign_id,
        "name": row.name,
        "channel": row.channel,
        "status": row.status,
        "budget": row.budget,
        "currency": row.currency,
    }


@router.post("/growth/campaigns/{campaign_id}/spend")
async def import_growth_campaign_spend(
    campaign_id: str,
    payload: CampaignSpendImportIn,
    db: Session = Depends(deps.get_db),
    admin: User = Depends(require_analytics_admin),
) -> Any:
    """Import controlled campaign expenditure (manual import or ad-platform sync)."""
    try:
        row = import_campaign_spend(
            db,
            campaign_id=campaign_id,
            spend_date=payload.spend_date,
            amount=payload.amount,
            currency=payload.currency,
            source_type=payload.source_type,
            notes=payload.notes,
            imported_by_user_id=admin.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return {
        "id": row.id,
        "campaign_id": row.campaign_id,
        "spend_date": row.spend_date.isoformat(),
        "amount": row.amount,
        "currency": row.currency,
        "source_type": row.source_type,
    }


@router.get("/growth/sellers/activation")
async def get_growth_seller_activation(
    days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    """Seller acquisition, activation, product moderation, and enquiry response metrics."""
    return get_seller_activation_summary(db, days=days)


@router.get("/growth/sellers/drilldown")
async def get_growth_seller_drilldown(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    only_unactivated: bool = Query(default=False),
    db: Session = Depends(deps.get_db),
    admin: User = Depends(require_identity_admin),
) -> Any:
    """Authorized admin drill-down into registered seller names, shop setup, and activation status (audit-logged)."""
    record_audit_access(
        db,
        admin_user_id=admin.id,
        action="view_seller_drilldown",
        resource="/api/v1/analytics/growth/sellers/drilldown",
        ip_address=request.client.host if request.client else None,
    )
    return {"items": get_seller_drilldown(db, limit=limit, only_unactivated=only_unactivated)}


@router.get("/growth/buyer-funnel")
async def get_growth_buyer_funnel(
    days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    """Buyer search, product view, enquiry, cart/checkout/order funnel, and demand gaps."""
    return get_buyer_funnel_summary(db, days=days)


@router.get("/growth/transactions")
async def get_growth_transactions(
    days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    """Authoritative Order & MobileTransaction revenue in KES (excluding unverified estimates)."""
    return get_transactions_revenue_summary(db, days=days)


@router.get("/growth/retention")
async def get_growth_retention(
    days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    """DAU/WAU/MAU, buyer/seller retention, 7/14/30-day inactivity, reactivations, and deactivations."""
    return get_retention_churn_summary(db, days=days)


@router.get("/growth/liquidity")
async def get_growth_liquidity(
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    """Marketplace inventory health, empty categories, and zero-view / zero-enquiry listings."""
    return get_inventory_liquidity_summary(db)


@router.get("/growth/traffic-quality")
async def get_growth_traffic_quality(
    days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(deps.get_db),
    _admin: User = Depends(require_analytics_admin),
) -> Any:
    """Kenyan vs international, organic/paid/referral, bot, and internal test traffic breakdown."""
    return get_traffic_quality_summary(db, days=days)
