"""SQLModel database models for Suqafuran Visitor Intelligence & Analytics."""

from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import uuid4

from sqlalchemy import Column, DateTime, Index, JSON, Text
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
    account_type: str = Field(default="anonymous", index=True, max_length=32)  # buyer | seller | agent | admin | anonymous
    current_activity: Optional[str] = Field(default=None, max_length=64)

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

    # First-touch & last-touch attribution
    traffic_channel: str = Field(default="direct", index=True, max_length=32)
    utm_source: Optional[str] = Field(default=None, max_length=100)
    utm_medium: Optional[str] = Field(default=None, max_length=100)
    utm_campaign: Optional[str] = Field(default=None, max_length=120)
    utm_content: Optional[str] = Field(default=None, max_length=120)
    utm_term: Optional[str] = Field(default=None, max_length=120)
    campaign_id: Optional[str] = Field(default=None, index=True, max_length=120)
    first_touch_source: Optional[str] = Field(default=None, max_length=100)
    first_touch_medium: Optional[str] = Field(default=None, max_length=100)
    first_touch_campaign: Optional[str] = Field(default=None, max_length=120)
    last_touch_source: Optional[str] = Field(default=None, max_length=100)
    last_touch_medium: Optional[str] = Field(default=None, max_length=100)
    last_touch_campaign: Optional[str] = Field(default=None, max_length=120)
    referrer_host: Optional[str] = Field(default=None, max_length=160)

    landing_page: Optional[str] = Field(default=None, max_length=500)
    last_page: Optional[str] = Field(default=None, max_length=500)
    page_views: int = Field(default=0)
    event_count: int = Field(default=0)
    searches_count: int = Field(default=0)
    products_viewed_count: int = Field(default=0)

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
    is_bot: bool = Field(default=False, index=True)
    is_suspicious: bool = Field(default=False, index=True)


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

    # Denormalized marketplace entity IDs & extended communication/campaign references (zero duplicated PII)
    listing_id: Optional[int] = Field(default=None, index=True)
    category_name: Optional[str] = Field(default=None, index=True, max_length=100)
    shop_id: Optional[int] = Field(default=None, index=True)
    account_type: Optional[str] = Field(default=None, max_length=32)
    source: str = Field(default="web_sdk", max_length=32)
    campaign_id: Optional[str] = Field(default=None, index=True, max_length=120)
    email_event_id: Optional[str] = Field(default=None, max_length=120)
    message_id: Optional[int] = Field(default=None)
    conversation_id: Optional[int] = Field(default=None, index=True)
    sender_user_id: Optional[int] = Field(default=None)
    recipient_user_id: Optional[int] = Field(default=None)
    delivery_status: Optional[str] = Field(default=None, max_length=32)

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


class AnalyticsIdentityLink(SQLModel, table=True):
    """Consented anonymous-to-authenticated visitor identity link ledger."""

    __tablename__ = "analytics_identity_link"
    __table_args__ = (
        Index("ix_vi_identity_link_user", "user_id", "linked_at"),
        Index("ix_vi_identity_link_anon", "anonymous_id", "session_id"),
    )

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=64)
    anonymous_id: str = Field(index=True, max_length=64)
    session_id: str = Field(index=True, max_length=64)
    user_id: int = Field(foreign_key="user.id", index=True)
    link_reason: str = Field(default="login", max_length=32)
    linked_events_count: int = Field(default=0)
    linked_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class AnalyticsOtpEvent(SQLModel, table=True):
    """Dedicated OTP and password reset monitoring table (ZERO OTP values or reset tokens)."""

    __tablename__ = "analytics_otp_event"
    __table_args__ = (
        Index("ix_otp_event_name_time", "event_name", "occurred_at"),
        Index("ix_otp_event_purpose_time", "purpose", "occurred_at"),
        Index("ix_otp_event_provider_time", "provider", "occurred_at"),
        Index("ix_otp_event_geo_time", "country", "city", "occurred_at"),
        Index("ix_otp_event_ident_time", "identifier_hash", "occurred_at"),
        Index("ix_otp_event_provider_msg", "provider_message_id"),
    )

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=64)
    event_id: str = Field(unique=True, index=True, max_length=64)
    event_name: str = Field(index=True, max_length=64)
    purpose: str = Field(default="registration", index=True, max_length=32)
    channel: str = Field(default="email", max_length=16)
    provider: str = Field(default="unknown", max_length=32)
    identifier_hash: str = Field(index=True, max_length=64)
    user_id: Optional[int] = Field(default=None, foreign_key="user.id", index=True)
    session_id: Optional[str] = Field(default=None, max_length=64)
    platform: str = Field(default="web", max_length=16)
    country: str = Field(default="Unknown", max_length=64)
    region: Optional[str] = Field(default=None, max_length=64)
    city: str = Field(default="Unknown City", max_length=64)
    delivery_status: str = Field(default="requested", max_length=32)
    provider_message_id: Optional[str] = Field(default=None, max_length=128)
    failure_category: Optional[str] = Field(default=None, max_length=64)
    latency_seconds: Optional[float] = Field(default=None)
    occurred_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False, index=True),
    )
    is_test: bool = Field(default=False, index=True)


class AnalyticsEmailEvent(SQLModel, table=True):
    """Dedicated transactional & marketing email communication intelligence table."""

    __tablename__ = "analytics_email_event"
    __table_args__ = (
        Index("ix_email_event_type_time", "event_type", "occurred_at"),
        Index("ix_email_event_scope_cat", "email_scope", "email_category", "occurred_at"),
        Index("ix_email_event_campaign_time", "campaign_id", "occurred_at"),
        Index("ix_email_event_user_time", "user_id", "occurred_at"),
        Index("ix_email_event_provider_msg", "provider_message_id"),
        Index("ix_email_event_token", "tracking_token"),
    )

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=64)
    event_id: str = Field(unique=True, index=True, max_length=128)
    provider_message_id: Optional[str] = Field(default=None, max_length=128)
    tracking_token: Optional[str] = Field(default=None, max_length=128)
    email_scope: str = Field(default="transactional", max_length=24)  # transactional | marketing
    email_category: str = Field(default="system_notification", max_length=48)
    campaign_id: Optional[str] = Field(default=None, max_length=120)
    campaign_name: Optional[str] = Field(default=None, max_length=160)
    email_subject: Optional[str] = Field(default=None, max_length=240)
    provider: str = Field(default="resend", max_length=32)
    user_id: Optional[int] = Field(default=None, foreign_key="user.id", index=True)
    recipient_hash: Optional[str] = Field(default=None, max_length=64)
    event_type: str = Field(index=True, max_length=32)
    is_automated_scanner: bool = Field(default=False)
    link_url: Optional[str] = Field(default=None, max_length=300)
    country: str = Field(default="Unknown", max_length=64)
    city: str = Field(default="Unknown City", max_length=64)
    failure_reason: Optional[str] = Field(default=None, max_length=200)
    occurred_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False, index=True),
    )
    is_test: bool = Field(default=False, index=True)


class AnalyticsMessageEvent(SQLModel, table=True):
    """Dedicated messaging metadata analytics table (STRICTLY ZERO PRIVATE MESSAGE CONTENT)."""

    __tablename__ = "analytics_message_event"
    __table_args__ = (
        Index("ix_msg_event_name_time", "event_name", "occurred_at"),
        Index("ix_msg_event_conv_time", "conversation_id", "occurred_at"),
        Index("ix_msg_event_sender_time", "sender_user_id", "occurred_at"),
        Index("ix_msg_event_recipient_time", "recipient_user_id", "occurred_at"),
        Index("ix_msg_event_geo_time", "sender_country", "sender_city", "occurred_at"),
    )

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=64)
    event_id: str = Field(unique=True, index=True, max_length=64)
    event_name: str = Field(index=True, max_length=32)
    message_id: Optional[int] = Field(default=None, index=True)
    conversation_id: Optional[int] = Field(default=None, index=True)
    listing_id: Optional[int] = Field(default=None)
    sender_user_id: int = Field(foreign_key="user.id", index=True)
    recipient_user_id: int = Field(foreign_key="user.id", index=True)
    sender_account_type: str = Field(default="buyer", max_length=24)
    recipient_account_type: str = Field(default="seller", max_length=24)
    delivery_status: str = Field(default="sent", max_length=24)
    has_attachment: bool = Field(default=False)
    platform: str = Field(default="web", max_length=16)
    sender_country: str = Field(default="Unknown", max_length=64)
    sender_city: str = Field(default="Unknown City", max_length=64)
    recipient_country: Optional[str] = Field(default=None, max_length=64)
    recipient_city: Optional[str] = Field(default=None, max_length=64)
    conversation_created_at: Optional[datetime] = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )
    read_at: Optional[datetime] = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )
    response_time_seconds: Optional[float] = Field(default=None)
    occurred_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False, index=True),
    )
    is_test: bool = Field(default=False, index=True)


class AnalyticsReportSchedule(SQLModel, table=True):
    """Configurable Africa/Nairobi (EAT) daily schedule for automated intelligence emails."""

    __tablename__ = "analytics_report_schedule"

    report_type: str = Field(primary_key=True, max_length=24)  # morning | midday | evening
    title: str = Field(max_length=160)
    enabled: bool = Field(default=True)
    schedule_hour_eat: int = Field(default=7)
    schedule_minute_eat: int = Field(default=0)
    timezone_name: str = Field(default="Africa/Nairobi", max_length=64)
    recipients: List[str] = Field(
        default_factory=lambda: ["petergatitu61@gmail.com", "brendakiambi254@gmail.com"],
        sa_column=Column(JSON, nullable=False),
    )
    cc_recipients: List[str] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False),
    )
    include_registered_names: bool = Field(default=True)
    grafana_base_url: str = Field(default="https://monitor.suqafuran.com", max_length=255)
    updated_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class AnalyticsReportHistory(SQLModel, table=True):
    """Audit & deduplication history of every generated and dispatched intelligence email."""

    __tablename__ = "analytics_report_history"
    __table_args__ = (
        Index("ix_report_history_type_gen", "report_type", "generated_at"),
        Index("ix_report_history_status_gen", "status", "generated_at"),
        Index("ix_report_history_date_eat", "report_date_eat", "report_type"),
    )

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=64)
    dedup_key: str = Field(unique=True, index=True, max_length=120)
    report_type: str = Field(index=True, max_length=24)
    trigger_source: str = Field(default="scheduled", max_length=24)  # scheduled | manual
    report_date_eat: str = Field(max_length=16)  # YYYY-MM-DD in Africa/Nairobi
    timezone_name: str = Field(default="Africa/Nairobi", max_length=64)
    period_start_utc: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    period_end_utc: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    is_partial_period: bool = Field(default=False)
    subject: str = Field(max_length=240)
    recipients: List[str] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False),
    )
    cc_recipients: List[str] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False),
    )
    status: str = Field(default="generating", max_length=32)  # generating | sent | failed | skipped_duplicate
    provider_used: Optional[str] = Field(default=None, max_length=32)
    provider_message_id: Optional[str] = Field(default=None, max_length=128)
    attempt_count: int = Field(default=0)
    error_message: Optional[str] = Field(default=None, sa_column=Column(Text, nullable=True))
    metrics_snapshot: Dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON, nullable=False),
    )
    generated_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    dispatched_at: Optional[datetime] = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )


class AnalyticsCriticalAlertLog(SQLModel, table=True):
    """Event-driven immediate critical alert dispatch log with cooldown deduplication."""

    __tablename__ = "analytics_critical_alert_log"
    __table_args__ = (
        Index("ix_crit_alert_key_time", "alert_key", "triggered_at"),
        Index("ix_crit_alert_type_time", "alert_type", "triggered_at"),
        Index("ix_crit_alert_status_time", "status", "triggered_at"),
    )

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=64)
    alert_key: str = Field(index=True, max_length=160)
    alert_type: str = Field(index=True, max_length=48)
    severity: str = Field(default="critical", max_length=16)  # critical | warning
    title: str = Field(max_length=200)
    summary: str = Field(sa_column=Column(Text, nullable=False))
    metric_snapshot: Dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON, nullable=False),
    )
    recipients: List[str] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False),
    )
    cc_recipients: List[str] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False),
    )
    status: str = Field(default="pending", max_length=32)  # pending | sent | failed | suppressed_cooldown
    provider_used: Optional[str] = Field(default=None, max_length=32)
    provider_message_id: Optional[str] = Field(default=None, max_length=128)
    error_message: Optional[str] = Field(default=None, sa_column=Column(Text, nullable=True))
    triggered_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    dispatched_at: Optional[datetime] = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )


class AnalyticsMarketingCampaign(SQLModel, table=True):
    """Marketing campaign registry for attribution, budgets, targets, and ROAS."""

    __tablename__ = "analytics_marketing_campaign"
    __table_args__ = (
        Index("ix_mkt_campaign_channel_status", "channel", "status"),
        Index("ix_mkt_campaign_dates", "start_date", "end_date"),
        {"extend_existing": True},
    )

    campaign_id: str = Field(primary_key=True, max_length=120)
    name: str = Field(max_length=200)
    objective: Optional[str] = Field(default=None, max_length=120)
    owner_name: Optional[str] = Field(default=None, max_length=120)
    channel: str = Field(default="paid_social", index=True, max_length=48)
    start_date: Optional[date] = Field(default=None)
    end_date: Optional[date] = Field(default=None)
    budget: Optional[float] = Field(default=None)
    currency: str = Field(default="KES", max_length=8)
    target_audience: Optional[str] = Field(default=None, max_length=200)
    target_registrations: Optional[int] = Field(default=None)
    target_activated_sellers: Optional[int] = Field(default=None)
    status: str = Field(default="active", index=True, max_length=24)  # draft | active | paused | completed
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    updated_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class AnalyticsCampaignSpend(SQLModel, table=True):
    """Controlled campaign expenditure records (manual import or future ad API sync)."""

    __tablename__ = "analytics_campaign_spend"
    __table_args__ = (
        Index("ix_mkt_spend_campaign_date", "campaign_id", "spend_date"),
        {"extend_existing": True},
    )

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=64)
    campaign_id: str = Field(foreign_key="analytics_marketing_campaign.campaign_id", index=True, max_length=120)
    spend_date: date = Field(index=True)
    amount: float = Field(default=0.0)
    currency: str = Field(default="KES", max_length=8)
    source_type: str = Field(default="manual_import", max_length=32)  # manual_import | api_sync
    notes: Optional[str] = Field(default=None, max_length=300)
    imported_by_user_id: Optional[int] = Field(default=None, foreign_key="user.id")
    created_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class AnalyticsAttributionTouch(SQLModel, table=True):
    """First-touch and last-touch attribution trail across anonymous and authenticated sessions."""

    __tablename__ = "analytics_attribution_touch"
    __table_args__ = (
        Index("ix_attr_touch_anon_type", "anonymous_id", "touch_type"),
        Index("ix_attr_touch_user_type", "user_id", "touch_type"),
        Index("ix_attr_touch_campaign_time", "campaign_id", "occurred_at"),
        {"extend_existing": True},
    )

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=64)
    anonymous_id: str = Field(index=True, max_length=64)
    session_id: str = Field(index=True, max_length=64)
    user_id: Optional[int] = Field(default=None, foreign_key="user.id", index=True)
    touch_type: str = Field(default="first", index=True, max_length=16)  # first | last
    channel: str = Field(default="direct", index=True, max_length=32)
    utm_source: Optional[str] = Field(default=None, max_length=100)
    utm_medium: Optional[str] = Field(default=None, max_length=100)
    utm_campaign: Optional[str] = Field(default=None, max_length=120)
    utm_content: Optional[str] = Field(default=None, max_length=120)
    utm_term: Optional[str] = Field(default=None, max_length=120)
    campaign_id: Optional[str] = Field(default=None, index=True, max_length=120)
    landing_page: Optional[str] = Field(default=None, max_length=500)
    referrer_host: Optional[str] = Field(default=None, max_length=160)
    country: Optional[str] = Field(default=None, max_length=64)
    city: Optional[str] = Field(default=None, max_length=64)
    occurred_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False, index=True),
    )


class AnalyticsAccountDeactivation(SQLModel, table=True):
    """Tracks user account deactivation requests and optional reasons."""

    __tablename__ = "analytics_account_deactivation"
    __table_args__ = (
        Index("ix_acct_deact_user_time", "user_id", "deactivated_at"),
        {"extend_existing": True},
    )

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=64)
    user_id: int = Field(foreign_key="user.id", index=True)
    account_type: str = Field(default="buyer", max_length=32)
    reason: Optional[str] = Field(default=None, max_length=300)
    source: str = Field(default="self_service", max_length=32)
    deactivated_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False, index=True),
    )


class AnalyticsAuditLog(SQLModel, table=True):
    """Audit trail for admin access to identifiable visitor, seller, and buyer records."""

    __tablename__ = "analytics_audit_log"
    __table_args__ = (
        Index("ix_vi_audit_admin_time", "admin_user_id", "occurred_at"),
        Index("ix_vi_audit_resource", "resource", "occurred_at"),
        {"extend_existing": True},
    )

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=64)
    admin_user_id: int = Field(foreign_key="user.id", index=True)
    action: str = Field(max_length=64)
    resource: str = Field(max_length=120)
    target_id: Optional[str] = Field(default=None, max_length=120)
    ip_address: Optional[str] = Field(default=None, max_length=64)
    occurred_at: datetime = Field(
        default_factory=utc_now,
        sa_column=Column(DateTime(timezone=True), nullable=False, index=True),
    )
