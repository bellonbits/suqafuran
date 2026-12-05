"""OTP, Password Reset, Email Communication (Resend/Brevo/SMTP), Webhook & Messaging Metadata Telemetry.

Security invariants:
- NEVER stores or logs OTP codes, password reset tokens, or plaintext passwords.
- NEVER stores or exposes private message bodies or attachment payloads.
- Verifies Svix HMAC-SHA256 signatures and deduplicates Resend webhook deliveries.
- Distinguishes provider acceptance from confirmed recipient delivery, and flags
  automated email scanners / Apple Mail Privacy Protection on measured opens/clicks.
"""

import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
import os
import re
import time
from typing import Any, Dict, Optional, Tuple
import uuid

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from app.core.config import settings
from app.core.metrics import (
    EMAIL_EVENTS_TOTAL,
    MESSAGING_EVENTS_TOTAL,
    OTP_EVENTS_TOTAL,
    PASSWORD_RESET_EVENTS_TOTAL,
)
from app.db.session import Session as DbSession, engine
from app.modules.analytics.models import (
    AnalyticsEmailEvent,
    AnalyticsMessageEvent,
    AnalyticsOtpEvent,
)
from app.modules.analytics.session_manager import session_manager

logger = logging.getLogger(__name__)

# Known automated email prefetchers, privacy proxies, and link security scanners
EMAIL_SCANNER_PATTERN = re.compile(
    r"(AppleImageProxy|GoogleImageProxy|YahooMailProxy|Outlook-iOS|Microsoft Office|"
    r"Proofpoint|Barracuda|Mimecast|Symantec|Sophos|FireEye|SafeLinks|URLDefense|"
    r"HeadlessChrome|bot|crawler|spider|curl/|python-requests|Go-http-client|libwww)",
    re.IGNORECASE,
)

EMAIL_CATEGORY_MAP = {
    "safety_otp": ("transactional", "email_verification"),
    "password_reset": ("transactional", "password_reset"),
    "password_change_alert": ("transactional", "login_security"),
    "login_alert": ("transactional", "login_security"),
    "security_alert": ("transactional", "login_security"),
    "suspicious_activity": ("transactional", "login_security"),
    "scam_warning": ("transactional", "login_security"),
    "account_protection": ("transactional", "login_security"),
    "onboarding_welcome": ("transactional", "account_registration"),
    "welcome": ("transactional", "account_registration"),
    "complete_profile": ("transactional", "account_update"),
    "staff_invitation": ("transactional", "account_update"),
    "subscription_ended": ("transactional", "account_update"),
    "message_notification": ("transactional", "buyer_notification"),
    "offer_received": ("transactional", "seller_notification"),
    "deal_update": ("transactional", "buyer_notification"),
    "new_listing_alert": ("transactional", "buyer_notification"),
    "saved_search_alert": ("transactional", "buyer_notification"),
    "price_drop_alert": ("transactional", "buyer_notification"),
    "promotional": ("marketing", "marketing_campaign"),
    "marketing": ("marketing", "marketing_campaign"),
    "campaign": ("marketing", "marketing_campaign"),
    "weekly_digest": ("marketing", "marketing_campaign"),
    "reengagement": ("marketing", "marketing_campaign"),
    "trending_items": ("marketing", "marketing_campaign"),
}


def hash_identifier(raw_identifier: str) -> str:
    """Salted SHA-256 hash so OTP/email analytics never store raw emails or phones."""
    salt = (settings.SECRET_KEY or "suqafuran")[:16]
    cleaned = (raw_identifier or "").strip().lower()
    return hashlib.sha256(f"{salt}|id|{cleaned}".encode()).hexdigest()[:32]


def detect_email_scanner(user_agent: Optional[str]) -> bool:
    """Detect Apple Mail Privacy Protection, GoogleImageProxy, or corporate link scanners."""
    if not user_agent:
        return True
    return bool(EMAIL_SCANNER_PATTERN.search(user_agent))


def classify_email_scope_and_category(
    email_type: Optional[str],
    campaign_id: Optional[str] = None,
) -> Tuple[str, str]:
    if campaign_id:
        return ("marketing", "marketing_campaign")
    key = (email_type or "").strip().lower()
    if key in EMAIL_CATEGORY_MAP:
        return EMAIL_CATEGORY_MAP[key]
    if any(w in key for w in ("promo", "campaign", "digest", "marketing", "reengage", "newsletter", "broadcast")):
        return ("marketing", "marketing_campaign")
    if "reset" in key:
        return ("transactional", "password_reset")
    if "otp" in key or "verif" in key:
        return ("transactional", "email_verification")
    if "seller" in key or "shop" in key or "listing" in key:
        return ("transactional", "seller_notification")
    if "buyer" in key or "order" in key or "deal" in key:
        return ("transactional", "buyer_notification")
    if "login" in key or "security" in key or "password" in key:
        return ("transactional", "login_security")
    return ("transactional", "system_notification")


# ─── 1. OTP & Password Reset Telemetry ───────────────────────────────────────

def record_otp_event(
    event_name: str,
    *,
    identifier: str,
    purpose: str = "registration",
    channel: str = "email",
    provider: str = "unknown",
    delivery_status: str = "requested",
    user_id: Optional[int] = None,
    session_id: Optional[str] = None,
    platform: str = "web",
    country: str = "Unknown",
    region: Optional[str] = None,
    city: Optional[str] = None,
    provider_message_id: Optional[str] = None,
    failure_category: Optional[str] = None,
    latency_seconds: Optional[float] = None,
    event_id: Optional[str] = None,
    is_test: bool = False,
    db: Optional[Session] = None,
) -> bool:
    """
    Persist an OTP or password-reset lifecycle event (metadata ONLY — never OTP values).
    Automatically tracks request-to-verification latency via Redis when possible.
    """
    ident_hash = hash_identifier(identifier)
    clean_city = (city or "").strip() or "Unknown City"
    eid = event_id or str(uuid.uuid4())

    # Track request timestamp in Redis so verification/reset computes exact elapsed latency
    req_ts_key = f"vi:otp_req_ts:{purpose}:{ident_hash}"
    r = session_manager._ensure_redis()
    if r is not None:
        try:
            if event_name in ("otp_requested", "otp_resent", "password_reset_requested"):
                r.set(req_ts_key, str(time.time()), ex=3600)
            elif latency_seconds is None and event_name in (
                "otp_verification_succeeded",
                "password_reset_completed",
            ):
                raw_ts = r.get(req_ts_key)
                if raw_ts:
                    latency_seconds = round(max(0.0, time.time() - float(raw_ts)), 2)
        except Exception:
            pass

    row = AnalyticsOtpEvent(
        event_id=eid,
        event_name=event_name[:64],
        purpose=purpose[:32],
        channel=channel[:16],
        provider=(provider or "unknown").lower()[:32],
        identifier_hash=ident_hash,
        user_id=user_id,
        session_id=session_id[:64] if session_id else None,
        platform=(platform or "web")[:16],
        country=(country or "Unknown")[:64],
        region=region[:64] if region else None,
        city=clean_city[:64],
        delivery_status=delivery_status[:32],
        provider_message_id=provider_message_id[:128] if provider_message_id else None,
        failure_category=failure_category[:64] if failure_category else None,
        latency_seconds=latency_seconds,
        occurred_at=datetime.now(timezone.utc),
        is_test=is_test,
    )

    try:
        if db is not None:
            db.add(row)
            db.commit()
        else:
            with DbSession(engine) as session:
                session.add(row)
                session.commit()
    except IntegrityError:
        if db is not None:
            db.rollback()
        return False
    except Exception as e:
        if db is not None:
            db.rollback()
        logger.debug(f"[VisitorIntelligence] record_otp_event error: {e}")
        return False

    if not is_test:
        OTP_EVENTS_TOTAL.labels(
            event_name=event_name,
            purpose=purpose,
            channel=channel,
            provider=(provider or "unknown").lower(),
            platform=platform or "web",
        ).inc()
        if purpose == "password_reset" or event_name.startswith("password_reset"):
            PASSWORD_RESET_EVENTS_TOTAL.labels(
                event_name=event_name,
                platform=platform or "web",
            ).inc()
    return True


# ─── 2. Email Communication & Campaign Intelligence ──────────────────────────

def record_email_event(
    event_type: str,
    *,
    email_scope: str = "transactional",
    email_category: str = "system_notification",
    provider: str = "resend",
    user_id: Optional[int] = None,
    recipient_email: Optional[str] = None,
    provider_message_id: Optional[str] = None,
    tracking_token: Optional[str] = None,
    campaign_id: Optional[str] = None,
    campaign_name: Optional[str] = None,
    email_subject: Optional[str] = None,
    is_automated_scanner: bool = False,
    link_url: Optional[str] = None,
    country: str = "Unknown",
    city: Optional[str] = None,
    failure_reason: Optional[str] = None,
    event_id: Optional[str] = None,
    is_test: bool = False,
    db: Optional[Session] = None,
) -> bool:
    """Persist a transactional or marketing email lifecycle event (deduplicated)."""
    eid = event_id or str(uuid.uuid4())
    clean_city = (city or "").strip() or "Unknown City"
    rec_hash = hash_identifier(recipient_email) if recipient_email else None

    row = AnalyticsEmailEvent(
        event_id=eid[:128],
        provider_message_id=provider_message_id[:128] if provider_message_id else None,
        tracking_token=tracking_token[:128] if tracking_token else None,
        email_scope=email_scope[:24],
        email_category=email_category[:48],
        campaign_id=str(campaign_id)[:120] if campaign_id else None,
        campaign_name=campaign_name[:160] if campaign_name else None,
        email_subject=email_subject[:240] if email_subject else None,
        provider=(provider or "resend").lower()[:32],
        user_id=user_id,
        recipient_hash=rec_hash,
        event_type=event_type[:32],
        is_automated_scanner=bool(is_automated_scanner),
        link_url=link_url[:300] if link_url else None,
        country=(country or "Unknown")[:64],
        city=clean_city[:64],
        failure_reason=failure_reason[:200] if failure_reason else None,
        occurred_at=datetime.now(timezone.utc),
        is_test=is_test,
    )

    try:
        if db is not None:
            db.add(row)
            db.commit()
        else:
            with DbSession(engine) as session:
                session.add(row)
                session.commit()
    except IntegrityError:
        if db is not None:
            db.rollback()
        return False
    except Exception as e:
        if db is not None:
            db.rollback()
        logger.debug(f"[VisitorIntelligence] record_email_event error: {e}")
        return False

    if not is_test:
        EMAIL_EVENTS_TOTAL.labels(
            email_scope=email_scope,
            email_category=email_category,
            event_type=event_type,
            provider=(provider or "resend").lower(),
        ).inc()
    return True


def verify_resend_webhook_signature(
    raw_body: bytes,
    *,
    svix_id: Optional[str],
    svix_timestamp: Optional[str],
    svix_signature: Optional[str],
    secret: Optional[str] = None,
    tolerance_seconds: int = 300,
) -> bool:
    """
    Verify Resend (Svix) webhook HMAC-SHA256 signature and replay window.
    Secret format from Resend dashboard: ``whsec_<base64-key>``.
    """
    wh_secret = secret or os.getenv("RESEND_WEBHOOK_SECRET") or ""
    if not wh_secret or not svix_id or not svix_timestamp or not svix_signature:
        return False

    try:
        ts = int(svix_timestamp)
        if abs(int(time.time()) - ts) > tolerance_seconds:
            return False
    except ValueError:
        return False

    key_b64 = wh_secret[6:] if wh_secret.startswith("whsec_") else wh_secret
    try:
        key_bytes = base64.b64decode(key_b64)
    except Exception:
        return False

    signed_content = f"{svix_id}.{svix_timestamp}.".encode("utf-8") + raw_body
    expected_sig = base64.b64encode(
        hmac.new(key_bytes, signed_content, hashlib.sha256).digest()
    ).decode("utf-8")

    # Svix header may contain multiple space-separated versioned signatures: "v1,<b64> v1,<b64>"
    for part in svix_signature.split(" "):
        if "," not in part:
            continue
        ver, sig_val = part.split(",", 1)
        if ver == "v1" and hmac.compare_digest(expected_sig, sig_val.strip()):
            return True
    return False


RESEND_EVENT_MAP = {
    "email.sent": "accepted",
    "email.delivered": "delivered",
    "email.delivery_delayed": "deferred",
    "email.bounced": "bounced",
    "email.complained": "complained",
    "email.opened": "opened",
    "email.clicked": "clicked",
}


def process_resend_webhook_payload(
    db: Session,
    payload: Dict[str, Any],
    *,
    svix_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Process a verified Resend webhook event with deduplication.
    Correlates provider_message_id with previously dispatched emails & OTPs so actual
    delivery confirmation is strictly separated from API acceptance.
    """
    wh_type = str(payload.get("type") or "").strip().lower()
    mapped_type = RESEND_EVENT_MAP.get(wh_type)
    if not mapped_type:
        return {"status": "ignored", "reason": f"unsupported_type:{wh_type}"}

    data = payload.get("data") or {}
    provider_msg_id = str(data.get("email_id") or data.get("id") or "").strip() or None
    to_list = data.get("to") or []
    recipient_email = str(to_list[0]).strip().lower() if isinstance(to_list, list) and to_list else None
    subject = str(data.get("subject") or "")[:240] or None
    click_info = data.get("click") or {}
    link_url = str(click_info.get("link") or "")[:300] or None
    ua = str(click_info.get("userAgent") or data.get("userAgent") or "") or None
    is_scanner = detect_email_scanner(ua) if mapped_type in ("opened", "clicked") else False

    dedup_id = f"resend:{svix_id}" if svix_id else f"resend:{provider_msg_id}:{mapped_type}:{int(time.time())}"

    # Look up prior outbound record to inherit user_id, email_scope, email_category, campaign_id
    prior = None
    if provider_msg_id:
        prior = db.execute(
            text(
                "SELECT user_id, email_scope, email_category, campaign_id, campaign_name, email_subject "
                "FROM analytics_email_event WHERE provider_message_id = :pmid "
                "ORDER BY occurred_at ASC LIMIT 1"
            ),
            {"pmid": provider_msg_id},
        ).mappings().first()

    user_id = prior["user_id"] if prior else None
    if not user_id and recipient_email:
        u_row = db.execute(
            text('SELECT id FROM "user" WHERE LOWER(email) = :em LIMIT 1'),
            {"em": recipient_email},
        ).first()
        if u_row:
            user_id = int(u_row[0])

    email_scope = prior["email_scope"] if prior else "transactional"
    email_category = prior["email_category"] if prior else "system_notification"
    campaign_id = prior["campaign_id"] if prior else None
    campaign_name = prior["campaign_name"] if prior else None
    eff_subject = subject or (prior["email_subject"] if prior else None)

    recorded = record_email_event(
        mapped_type,
        email_scope=email_scope,
        email_category=email_category,
        provider="resend",
        user_id=user_id,
        recipient_email=recipient_email,
        provider_message_id=provider_msg_id,
        campaign_id=campaign_id,
        campaign_name=campaign_name,
        email_subject=eff_subject,
        is_automated_scanner=is_scanner,
        link_url=link_url,
        failure_reason=str(data.get("bounce", {}).get("message") or "")[:200] or None,
        event_id=dedup_id,
        db=db,
    )

    # Also update OTP delivery confirmation/failure if this Resend email was an OTP or password reset!
    if provider_msg_id and mapped_type in ("delivered", "bounced", "complained"):
        otp_prior = db.execute(
            text(
                "SELECT purpose, identifier_hash, user_id, platform, country, region, city "
                "FROM analytics_otp_event WHERE provider_message_id = :pmid "
                "ORDER BY occurred_at ASC LIMIT 1"
            ),
            {"pmid": provider_msg_id},
        ).mappings().first()
        if otp_prior:
            otp_ev_name = "otp_delivery_confirmed" if mapped_type == "delivered" else "otp_delivery_failed"
            record_otp_event(
                otp_ev_name,
                identifier=otp_prior["identifier_hash"],
                purpose=otp_prior["purpose"],
                channel="email",
                provider="resend",
                delivery_status="delivered" if mapped_type == "delivered" else "failed",
                user_id=otp_prior["user_id"],
                platform=otp_prior["platform"],
                country=otp_prior["country"],
                region=otp_prior["region"],
                city=otp_prior["city"],
                provider_message_id=provider_msg_id,
                failure_category=mapped_type if mapped_type != "delivered" else None,
                event_id=f"otp_{dedup_id}",
                db=db,
            )

    return {"status": "recorded" if recorded else "deduplicated", "event_type": mapped_type}


# ─── 3. Messaging Metadata Telemetry (Zero Private Message Content) ──────────

def record_message_event(
    event_name: str,
    *,
    sender_user_id: int,
    recipient_user_id: int,
    message_id: Optional[int] = None,
    conversation_id: Optional[int] = None,
    listing_id: Optional[int] = None,
    sender_account_type: str = "buyer",
    recipient_account_type: str = "seller",
    delivery_status: str = "sent",
    has_attachment: bool = False,
    platform: str = "web",
    sender_country: str = "Unknown",
    sender_city: Optional[str] = None,
    recipient_country: Optional[str] = None,
    recipient_city: Optional[str] = None,
    conversation_created_at: Optional[datetime] = None,
    read_at: Optional[datetime] = None,
    response_time_seconds: Optional[float] = None,
    event_id: Optional[str] = None,
    is_test: bool = False,
    db: Optional[Session] = None,
) -> bool:
    """
    Record metadata-only messaging activity (NEVER stores message text or attachments).
    Computes real response_time_seconds when a participant replies in the conversation.
    """
    eid = event_id or str(uuid.uuid4())
    clean_sender_city = (sender_city or "").strip() or "Unknown City"
    now = datetime.now(timezone.utc)

    def _save(sess: Session) -> bool:
        nonlocal response_time_seconds
        if response_time_seconds is None and event_name == "message_sent" and conversation_id:
            # Find last message from the OTHER participant in this conversation to compute response time
            prev = sess.execute(
                text(
                    "SELECT occurred_at FROM analytics_message_event "
                    "WHERE conversation_id = :cid AND event_name = 'message_sent' "
                    "AND sender_user_id = :other_uid "
                    "ORDER BY occurred_at DESC LIMIT 1"
                ),
                {"cid": conversation_id, "other_uid": recipient_user_id},
            ).first()
            if prev and prev[0]:
                prev_dt = prev[0]
                if isinstance(prev_dt, str):
                    try:
                        prev_dt = datetime.fromisoformat(prev_dt.replace("Z", "+00:00"))
                    except Exception:
                        prev_dt = None
                if prev_dt is not None:
                    if prev_dt.tzinfo is None:
                        prev_dt = prev_dt.replace(tzinfo=timezone.utc)
                    delta = (now - prev_dt).total_seconds()
                    if 0 <= delta <= 86400 * 7:
                        response_time_seconds = round(delta, 1)

        row = AnalyticsMessageEvent(
            event_id=eid[:64],
            event_name=event_name[:32],
            message_id=message_id,
            conversation_id=conversation_id,
            listing_id=listing_id,
            sender_user_id=sender_user_id,
            recipient_user_id=recipient_user_id,
            sender_account_type=sender_account_type[:24],
            recipient_account_type=recipient_account_type[:24],
            delivery_status=delivery_status[:24],
            has_attachment=bool(has_attachment),
            platform=(platform or "web")[:16],
            sender_country=(sender_country or "Unknown")[:64],
            sender_city=clean_sender_city[:64],
            recipient_country=recipient_country[:64] if recipient_country else None,
            recipient_city=recipient_city[:64] if recipient_city else None,
            conversation_created_at=conversation_created_at,
            read_at=read_at,
            response_time_seconds=response_time_seconds,
            occurred_at=now,
            is_test=is_test,
        )
        sess.add(row)
        sess.commit()
        return True

    try:
        if db is not None:
            _save(db)
        else:
            with DbSession(engine) as sess:
                _save(sess)
    except IntegrityError:
        if db is not None:
            db.rollback()
        return False
    except Exception as e:
        if db is not None:
            db.rollback()
        logger.debug(f"[VisitorIntelligence] record_message_event error: {e}")
        return False

    if not is_test:
        MESSAGING_EVENTS_TOTAL.labels(
            event_name=event_name,
            platform=platform or "web",
        ).inc()
    return True
