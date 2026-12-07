"""Strict Pydantic v2 schemas and PII sanitization for Visitor Intelligence events."""

from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


ALLOWED_EVENT_NAMES = frozenset({
    # Core session & navigation
    "session_start",
    "session_end",
    "heartbeat",
    "page_view",
    "view_category",
    # Search intelligence
    "search",
    "search_results",
    "search_no_results",
    "search_result_click",
    # Product & buyer engagement
    "view_item",
    "seller_profile_view",
    "favorite_item",
    "share_item",
    "contact_seller",
    "enquiry_initiated",
    "add_to_cart",
    "begin_checkout",
    "checkout_abandoned",
    "purchase",
    # Registration & verification journey (9-stage funnel)
    "sign_up_started",
    "account_type_selected",
    "registration_details_submitted",
    "verification_started",
    "verification_delivered",
    "verification_completed",
    "verification_failed",
    "profile_completed",
    "dashboard_reached",
    "sign_up_completed",
    "login",
    # Seller journey
    "seller_registration_started",
    "seller_registration_completed",
    "shop_created",
    "listing_created",
    "listing_image_uploaded",
    "listing_published",
    "listing_viewed",
    "product_approved",
    "product_rejected",
    # Account lifecycle
    "account_deactivated",
    "account_reactivated",
    # OTP & verification lifecycle (zero OTP values)
    "otp_requested",
    "otp_generated",
    "otp_dispatch_started",
    "otp_dispatch_succeeded",
    "otp_delivery_confirmed",
    "otp_delivery_failed",
    "otp_verification_attempted",
    "otp_verification_succeeded",
    "otp_verification_failed",
    "otp_expired",
    "otp_resent",
    # Password reset lifecycle (zero reset tokens)
    "password_reset_requested",
    "password_reset_completed",
    "password_reset_failed",
    "password_reset_expired",
    # Email communication lifecycle
    "email_queued",
    "email_sending_started",
    "email_accepted",
    "email_delivered",
    "email_bounced",
    "email_failed",
    "email_deferred",
    "email_complained",
    "email_opened",
    "email_clicked",
    "email_unsubscribed",
    # Messaging metadata lifecycle (zero message contents)
    "message_sent",
    "message_accepted",
    "message_delivered",
    "message_read",
    "message_failed",
    "conversation_started",
    "conversation_reopened",
    "conversation_archived",
    # Technical telemetry
    "frontend_error",
})

SENSITIVE_KEY_PATTERN = re.compile(
    r"(password|passwd|pwd|otp|pin|secret|token|authorization|cookie|email|phone|mobile|"
    r"message_body|message_text|chat_text|credit_card|card_number|cvv|ssn|national_id)",
    re.IGNORECASE,
)

EMAIL_VALUE_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_VALUE_PATTERN = re.compile(r"(?:\+?\d[\d\s\-()]{8,16}\d)")
CONTROL_CHARS_PATTERN = re.compile(r"[\x00-\x1f\x7f]")

MAX_PROPERTY_KEYS = 30
MAX_STRING_VALUE_LEN = 300


def sanitize_string(value: Optional[str], max_len: int = MAX_STRING_VALUE_LEN) -> Optional[str]:
    if value is None:
        return None
    cleaned = CONTROL_CHARS_PATTERN.sub("", str(value)).strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len]
    return cleaned


def scrub_pii_from_value(value: Any, depth: int = 0) -> Any:
    """Recursively strip PII, control chars, and oversized payloads from event properties."""
    if depth > 3:
        return None
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        s = sanitize_string(value, MAX_STRING_VALUE_LEN) or ""
        s = EMAIL_VALUE_PATTERN.sub("[redacted_email]", s)
        # Redact phone-like strings only if not a timestamp/UUID/URL path
        if not s.startswith("/") and not s.startswith("http") and len(s) <= 24:
            s = PHONE_VALUE_PATTERN.sub("[redacted_phone]", s)
        return s
    if isinstance(value, list):
        return [scrub_pii_from_value(v, depth + 1) for v in value[:20]]
    if isinstance(value, dict):
        sanitized: Dict[str, Any] = {}
        for idx, (k, v) in enumerate(value.items()):
            if idx >= MAX_PROPERTY_KEYS:
                break
            key_str = sanitize_string(str(k), 64) or ""
            if not key_str or SENSITIVE_KEY_PATTERN.search(key_str):
                continue
            sanitized[key_str] = scrub_pii_from_value(v, depth + 1)
        return sanitized
    return sanitize_string(str(value), MAX_STRING_VALUE_LEN)


class AnalyticsEventIn(BaseModel):
    event_id: str = Field(..., min_length=8, max_length=64)
    event_name: str = Field(..., min_length=2, max_length=64)
    session_id: str = Field(..., min_length=6, max_length=64)
    anonymous_id: str = Field(..., min_length=6, max_length=64)
    user_id: Optional[int] = Field(default=None)
    platform: Literal["web", "android", "ios"] = Field(default="web")
    timestamp: Optional[datetime] = Field(default=None)
    page_url: Optional[str] = Field(default=None, max_length=500)
    screen_name: Optional[str] = Field(default=None, max_length=128)
    event_properties: Dict[str, Any] = Field(default_factory=dict)
    # Client-supplied country/city are accepted ONLY as fallback labels for native apps
    # when Cloudflare headers are absent; server-side trusted GeoIP always takes precedence.
    country: Optional[str] = Field(default=None, max_length=64)
    city: Optional[str] = Field(default=None, max_length=64)
    application_version: Optional[str] = Field(default=None, max_length=32)
    is_returning: Optional[bool] = Field(default=False)
    utm_source: Optional[str] = Field(default=None, max_length=100)
    utm_medium: Optional[str] = Field(default=None, max_length=100)
    utm_campaign: Optional[str] = Field(default=None, max_length=120)
    utm_content: Optional[str] = Field(default=None, max_length=120)
    utm_term: Optional[str] = Field(default=None, max_length=120)
    first_touch_source: Optional[str] = Field(default=None, max_length=100)
    first_touch_medium: Optional[str] = Field(default=None, max_length=100)
    first_touch_campaign: Optional[str] = Field(default=None, max_length=120)
    last_touch_source: Optional[str] = Field(default=None, max_length=100)
    last_touch_medium: Optional[str] = Field(default=None, max_length=100)
    last_touch_campaign: Optional[str] = Field(default=None, max_length=120)
    referrer: Optional[str] = Field(default=None, max_length=500)
    # Extended schema references (never trust client-supplied user_id; derived server-side)
    account_type: Optional[str] = Field(default=None, max_length=32)
    source: Optional[str] = Field(default="web_sdk", max_length=32)
    campaign_id: Optional[str] = Field(default=None, max_length=120)
    email_event_id: Optional[str] = Field(default=None, max_length=120)
    message_id: Optional[int] = Field(default=None)
    conversation_id: Optional[int] = Field(default=None)
    sender_user_id: Optional[int] = Field(default=None)
    recipient_user_id: Optional[int] = Field(default=None)
    delivery_status: Optional[str] = Field(default=None, max_length=32)
    is_test: bool = Field(default=False)

    @field_validator("event_id")
    @classmethod
    def validate_event_id(cls, v: str) -> str:
        s = v.strip()
        try:
            UUID(s)
        except ValueError:
            # Accept clean alphanumeric/dash IDs for mobile SDK fallback
            if not re.match(r"^[A-Za-z0-9_-]{8,64}$", s):
                raise ValueError("event_id must be a valid UUID or safe identifier")
        return s

    @field_validator("event_name")
    @classmethod
    def validate_event_name(cls, v: str) -> str:
        name = v.strip().lower()
        if name not in ALLOWED_EVENT_NAMES:
            raise ValueError(f"Unsupported event_name: {name}")
        return name

    @field_validator("session_id", "anonymous_id")
    @classmethod
    def validate_safe_id(cls, v: str) -> str:
        s = v.strip()
        if not re.match(r"^[A-Za-z0-9_.:-]{6,64}$", s):
            raise ValueError("Invalid identifier format")
        return s

    @field_validator("page_url")
    @classmethod
    def sanitize_page_url(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return None
        cleaned = sanitize_string(v, 500) or ""
        # Strip sensitive query params (token, email, otp, password) from URLs
        if "?" in cleaned:
            path, query = cleaned.split("?", 1)
            safe_pairs = []
            for part in query.split("&"):
                k = part.split("=", 1)[0]
                if not SENSITIVE_KEY_PATTERN.search(k):
                    safe_pairs.append(part)
            cleaned = f"{path}?{'&'.join(safe_pairs)}" if safe_pairs else path
        return cleaned

    @field_validator("event_properties")
    @classmethod
    def sanitize_event_properties(cls, v: Dict[str, Any]) -> Dict[str, Any]:
        return scrub_pii_from_value(v or {})

    @field_validator("timestamp")
    @classmethod
    def ensure_tz_aware(cls, v: Optional[datetime]) -> Optional[datetime]:
        if v is None:
            return None
        if v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v.astimezone(timezone.utc)


class AnalyticsBatchIn(BaseModel):
    events: List[AnalyticsEventIn] = Field(..., min_length=1, max_length=50)


class IngestResponse(BaseModel):
    accepted: int
    deduplicated: int = 0
    ignored_bots: int = 0
    status: str = "ok"
