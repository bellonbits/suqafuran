"""SQLModel database models for Suqafuran Visitor Intelligence & Analytics."""

from datetime import date, datetime, timezone
from typing import Any, Dict, Optional
from uuid import uuid4

from sqlalchemy import Column, DateTime, Index, JSON
from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AnalyticsSession(SQLModel, table=True):
    """Visitor session lifecycle across Web, Android, and iOS."""

    __tablename__ = "analytics_session"
    __table_args__ = (
        Index("ix_analytics_session_last_seen", "last_seen_at"),
        Index("ix_analytics_session_started_platform", "started_at", "platform"),
        Index("ix_analytics_session_country_city", "country", "city"),
        Index("ix_analytics_session_channel", "traffic_channel", "started_at"),
    )

    session_id: str = Field(primary_key=True, max_length=64)
    anonymous_id: str = Field(index=True, max_length=64)
    user_id: Optional[int] = Field(default=None, foreign_key="user.id", index=True)

    is_returning: bool = Field(default=False, index=True)
    is_registered: bool = Field(default=False, index=True)

    platform: str = Field(default="web", index=True, max_length=16)  # web | android | ios
    device_type: str = Field(default="desktop", max_length=16)  # mobile | tablet | desktop
    os_name: str = Field(default="Unknown", max_length=48)
    browser_name: str = Field(default="Unknown", max_length=48)
    app_version: Optional[str] = Field(default=None, max_length=32)

    # Approximate IP-based geolocation (trusted Cloudflare/proxy headers only)
    country: str = Field(default="Unknown", index=True, max_length=64)
    country_code: Optional[str] = Field(default=None, index=True, max_length=8)
    region: Optional[str] = Field(default=None, max_length=64)
    city: Optional[str] = Field(default=None, index=True, max_length=64)
    latitude: Optional[float] = Field(default=None)
    longitude: Optional[float] = Field(default=None)

    # First-touch attribution
    traffic_channel: str = Field(default="direct", index=True, max_length=32)
    utm_source: Optional[str] = Field(default=None, max_length=100)
    utm_medium: Optional[str] = Field(default=None, max_length=100)
    utm_campaign: Optional[str] = Field(default=None, max_length=120)
    referrer_host: Optional[str] = Field(default=None, max_length=160)

    landing_page: Optional[str] = Field(default=None, max_length=500)
    last_page: Optional[str] = Field(default=None, max_length=500)
    page_views: int = Field(default=0)
    event_count: int = Field(default=0)

    started_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False, index=True),
    )
    last_seen_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    ended_at: Optional[datetime] = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )
    duration_seconds: int = Field(default=0)
    is_test: bool = Field(default=False, index=True)


class AnalyticsEvent(SQLModel, table=True):
    """Standardized, idempotent event log across Web, Android, and iOS."""

    __tablename__ = "visitor_analytics_event"
    __table_args__ = (
        Index("ix_vi_event_name_time", "event_name", "occurred_at"),
        Index("ix_vi_event_session_time", "session_id", "occurred_at"),
        Index("ix_vi_event_platform_time", "platform", "occurred_at"),
        Index("ix_vi_event_country_time", "country", "occurred_at"),
        Index("ix_vi_event_listing_time", "listing_id", "occurred_at"),
    )

    event_id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=64)
    event_name: str = Field(index=True, max_length=64)
    session_id: str = Field(index=True, max_length=64)
    anonymous_id: str = Field(index=True, max_length=64)
    user_id: Optional[int] = Field(default=None, foreign_key="user.id", index=True)

    platform: str = Field(default="web", index=True, max_length=16)
    device_type: str = Field(default="desktop", max_length=16)
    os_name: str = Field(default="Unknown", max_length=48)
    browser_name: str = Field(default="Unknown", max_length=48)
    app_version: Optional[str] = Field(default=None, max_length=32)

    page_url: Optional[str] = Field(default=None, max_length=500)
    screen_name: Optional[str] = Field(default=None, max_length=128)

    country: str = Field(default="Unknown", index=True, max_length=64)
    country_code: Optional[str] = Field(default=None, max_length=8)
    region: Optional[str] = Field(default=None, max_length=64)
    city: Optional[str] = Field(default=None, index=True, max_length=64)
    latitude: Optional[float] = Field(default=None)
    longitude: Optional[float] = Field(default=None)

    traffic_channel: str = Field(default="direct", max_length=32)
    utm_source: Optional[str] = Field(default=None, max_length=100)
    utm_medium: Optional[str] = Field(default=None, max_length=100)
    utm_campaign: Optional[str] = Field(default=None, max_length=120)

    # Denormalized marketplace entity IDs for fast Grafana SQL & API queries
    listing_id: Optional[int] = Field(default=None, index=True)
    category_name: Optional[str] = Field(default=None, index=True, max_length=100)
    shop_id: Optional[int] = Field(default=None, index=True)

    event_properties: Dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON, nullable=False),
    )

    occurred_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False, index=True),
    )
    received_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    is_test: bool = Field(default=False, index=True)


class AnalyticsSearchLog(SQLModel, table=True):
    """Dedicated Search Intelligence table tracking demand, zero-results, and conversions."""

    __tablename__ = "analytics_search_log"
    __table_args__ = (
        Index("ix_analytics_search_query_time", "query_normalized", "searched_at"),
        Index("ix_analytics_search_zero_time", "is_zero_result", "searched_at"),
        Index("ix_analytics_search_geo_time", "country", "city", "searched_at"),
        Index("ix_analytics_search_session_time", "session_id", "searched_at"),
    )

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=64)
    event_id: str = Field(unique=True, index=True, max_length=64)
    session_id: str = Field(index=True, max_length=64)
    anonymous_id: str = Field(index=True, max_length=64)
    user_id: Optional[int] = Field(default=None, foreign_key="user.id", index=True)

    platform: str = Field(default="web", index=True, max_length=16)
    query_raw: str = Field(max_length=200)
    query_normalized: str = Field(index=True, max_length=200)
    selected_category: Optional[str] = Field(default=None, index=True, max_length=100)

    results_count: int = Field(default=0, index=True)
    is_zero_result: bool = Field(default=False, index=True)
    is_low_result: bool = Field(default=False, index=True)  # 1..3 returned items

    # Post-search outcome attribution (updated when visitor clicks/views/contacts in same session)
    clicked_result: bool = Field(default=False, index=True)
    opened_product: bool = Field(default=False, index=True)
    contacted_seller: bool = Field(default=False, index=True)

    country: str = Field(default="Unknown", index=True, max_length=64)
    city: Optional[str] = Field(default=None, index=True, max_length=64)

    searched_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False, index=True),
    )
    is_test: bool = Field(default=False, index=True)


class AnalyticsDailySummary(SQLModel, table=True):
    """Pre-aggregated daily rollups generated by Celery for fast historical Grafana queries."""

    __tablename__ = "analytics_daily_summary"
    __table_args__ = (
        Index("ix_analytics_daily_lookup", "metric_date", "platform", "country", "traffic_channel", unique=True),
    )

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=64)
    metric_date: date = Field(index=True)
    platform: str = Field(default="web", max_length=16)
    country: str = Field(default="Unknown", max_length=64)
    traffic_channel: str = Field(default="direct", max_length=32)

    total_sessions: int = Field(default=0)
    unique_visitors: int = Field(default=0)
    new_visitors: int = Field(default=0)
    returning_visitors: int = Field(default=0)
    registered_sessions: int = Field(default=0)
    page_views: int = Field(default=0)
    searches: int = Field(default=0)
    zero_result_searches: int = Field(default=0)
    product_views: int = Field(default=0)
    seller_contacts: int = Field(default=0)
    signups_started: int = Field(default=0)
    signups_completed: int = Field(default=0)
    listings_published: int = Field(default=0)
    avg_session_seconds: float = Field(default=0.0)

    updated_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
