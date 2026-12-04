"""FastAPI router for Suqafuran Real-Time Visitor Intelligence & Analytics."""

import asyncio
import json
import logging
from typing import Any, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, WebSocket, WebSocketDisconnect, status
from sqlmodel import Session

from app.api import deps
from app.models.user import User
from app.modules.analytics.permissions import require_analytics_admin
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
