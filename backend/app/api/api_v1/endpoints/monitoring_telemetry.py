"""Mobile (Android/iOS) telemetry ingestion & monitoring integration status endpoints."""

from typing import Optional
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.api import deps
from app.core.metrics import MOBILE_TELEMETRY_TOTAL, MOBILE_STARTUP_SECONDS, SECURITY_EVENTS_TOTAL
from app.models.user import User
from app.services.external_monitoring_service import (
    collect_cloudflare_metrics,
    collect_ga4_metrics,
    refresh_celery_queue_metrics,
)

router = APIRouter()

ALLOWED_MOBILE_PLATFORMS = {"android", "ios"}
ALLOWED_EVENT_TYPES = {"startup", "crash", "network_failure", "auth_failure", "api_error", "session_active"}


class MobileTelemetryIn(BaseModel):
    platform: str = Field(..., description="android or ios")
    app_version: str = Field(default="unknown", max_length=32)
    os_name: str = Field(default="unknown", max_length=32)
    event_type: str = Field(..., description="startup, crash, network_failure, auth_failure, api_error, session_active")
    duration_ms: Optional[float] = Field(default=None, ge=0, le=120000)


@router.post("/mobile-telemetry")
def ingest_mobile_telemetry(payload: MobileTelemetryIn, request: Request) -> dict:
    """
    Lightweight, privacy-preserving mobile telemetry endpoint for Android & iOS Capacitor apps.
    Collects no device IDs, IMEI, MAC addresses, or user PII.
    """
    plat = payload.platform.strip().lower()
    if plat not in ALLOWED_MOBILE_PLATFORMS:
        plat = "unknown"

    ev = payload.event_type.strip().lower()
    if ev not in ALLOWED_EVENT_TYPES:
        ev = "api_error"

    ver = (payload.app_version or "unknown").strip()[:24]
    os_n = (payload.os_name or plat).strip()[:24]

    MOBILE_TELEMETRY_TOTAL.labels(
        platform=plat,
        app_version=ver,
        event_type=ev,
        os_name=os_n,
    ).inc()

    if ev == "startup" and payload.duration_ms is not None:
        MOBILE_STARTUP_SECONDS.labels(platform=plat, app_version=ver).observe(payload.duration_ms / 1000.0)

    if ev == "auth_failure":
        SECURITY_EVENTS_TOTAL.labels(event_type="mobile_auth_failure", platform=plat).inc()

    return {"accepted": True}


@router.get("/integrations/status")
def monitoring_integrations_status(
    current_user: User = Depends(deps.get_current_active_superuser),
) -> dict:
    """Admin-only status check & manual refresh for Cloudflare, GA4, and Celery queue metrics."""
    refresh_celery_queue_metrics()
    cf = collect_cloudflare_metrics()
    ga4 = collect_ga4_metrics()
    return {
        "cloudflare": cf,
        "ga4": ga4,
        "celery_queues_refreshed": True,
    }
