"""Service layer orchestrating Visitor Intelligence ingestion and admin analytics queries."""

from typing import Any, Dict, List, Optional
from fastapi import BackgroundTasks, Request
from sqlmodel import Session

from app.modules.analytics.event_processor import (
    extract_request_context,
    persist_events_batch,
)
from app.modules.analytics.repository import analytics_repository
from app.modules.analytics.schemas import AnalyticsEventIn, IngestResponse
from app.modules.analytics.session_manager import session_manager
from app.utils.security_alerts import get_real_client_ip


class VisitorAnalyticsService:
    def ingest(
        self,
        events: List[AnalyticsEventIn],
        request: Request,
        background_tasks: BackgroundTasks,
        authenticated_user_id: Optional[int],
    ) -> IngestResponse:
        geo, device_type, os_name, browser_name, is_bot = extract_request_context(request)

        # Ignore obvious automated crawlers/bots unless explicitly flagged as synthetic test
        if is_bot and not all(e.is_test for e in events):
            return IngestResponse(accepted=0, deduplicated=0, ignored_bots=len(events))

        background_tasks.add_task(
            persist_events_batch,
            events,
            authenticated_user_id=authenticated_user_id,
            geo=geo,
            device_type=device_type,
            os_name=os_name,
            browser_name=browser_name,
            client_ip=get_real_client_ip(request),
        )
        return IngestResponse(accepted=len(events), deduplicated=0, ignored_bots=0)

    def get_live(self, window_seconds: int = 300) -> Dict[str, Any]:
        return session_manager.get_live_snapshot(window_seconds=window_seconds)

    def get_overview(self, db: Session, hours: int = 24, platform: Optional[str] = None) -> Dict[str, Any]:
        return analytics_repository.get_overview(db, hours=hours, platform=platform)

    def get_geo(self, db: Session, hours: int = 168, platform: Optional[str] = None) -> Dict[str, Any]:
        return analytics_repository.get_geo(db, hours=hours, platform=platform)

    def get_searches(
        self,
        db: Session,
        hours: int = 168,
        category: Optional[str] = None,
        country: Optional[str] = None,
        platform: Optional[str] = None,
        limit: int = 30,
    ) -> Dict[str, Any]:
        return analytics_repository.get_searches(
            db, hours=hours, category=category, country=country, platform=platform, limit=limit
        )

    def get_funnel(self, db: Session, hours: int = 168, platform: Optional[str] = None) -> Dict[str, Any]:
        return analytics_repository.get_funnel(db, hours=hours, platform=platform)

    def get_products(self, db: Session, hours: int = 168, limit: int = 25) -> Dict[str, Any]:
        return analytics_repository.get_products(db, hours=hours, limit=limit)

    def get_sellers(self, db: Session, hours: int = 168, limit: int = 25) -> Dict[str, Any]:
        return analytics_repository.get_sellers(db, hours=hours, limit=limit)

    def get_acquisition(self, db: Session, hours: int = 168) -> Dict[str, Any]:
        return analytics_repository.get_acquisition(db, hours=hours)

    def get_retention(self, db: Session, days: int = 30) -> Dict[str, Any]:
        return analytics_repository.get_retention(db, days=days)

    def anonymize_user(self, db: Session, user_id: int) -> Dict[str, int]:
        return analytics_repository.anonymize_user_records(db, user_id=user_id)


visitor_analytics_service = VisitorAnalyticsService()
