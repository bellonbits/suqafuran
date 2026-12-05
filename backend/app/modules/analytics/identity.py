"""Registered visitor identity resolution and consented anonymous-to-user session linking."""

from datetime import datetime, timedelta, timezone
import logging
from typing import Optional

from sqlalchemy import text
from sqlmodel import Session

from app.models.user import User
from app.modules.analytics.models import AnalyticsIdentityLink
from app.modules.analytics.session_manager import session_manager

logger = logging.getLogger(__name__)

EVENT_ACTIVITY_MAP = {
    "session_start": "Browsing",
    "page_view": "Browsing",
    "view_category": "Browsing category",
    "search": "Searching",
    "search_results": "Searching",
    "search_no_results": "Searching",
    "view_item": "Viewing listing",
    "listing_viewed": "Viewing listing",
    "favorite_item": "Saving listing",
    "share_item": "Sharing listing",
    "contact_seller": "Contacting seller",
    "add_to_cart": "Adding to cart",
    "begin_checkout": "Checkout",
    "purchase": "Completing order",
    "sign_up_started": "Registering",
    "account_type_selected": "Registering",
    "registration_details_submitted": "Registering",
    "verification_started": "Verifying account",
    "verification_delivered": "Verifying account",
    "verification_completed": "Verifying account",
    "sign_up_completed": "Registered",
    "login": "Logged in",
    "listing_created": "Creating listing",
    "listing_image_uploaded": "Uploading photos",
    "listing_published": "Published listing",
    "shop_created": "Creating shop",
    "message_sent": "Messaging",
    "message_read": "Messaging",
    "conversation_started": "Messaging",
    "password_reset_requested": "Resetting password",
    "password_reset_completed": "Resetting password",
}


def human_activity_from_event(event_name: str) -> str:
    return EVENT_ACTIVITY_MAP.get(event_name, "Active")


def account_type_for_user(user: Optional[User]) -> str:
    if user is None:
        return "anonymous"
    if getattr(user, "is_admin", False):
        return "admin"
    if getattr(user, "is_agent", False):
        return "agent"
    if getattr(user, "business_name", None) and str(user.business_name).strip():
        return "seller"
    return "buyer"


def resolve_account_type(db: Session, user_id: Optional[int]) -> str:
    """Resolve authoritative account_type from the Suqafuran user database."""
    if not user_id:
        return "anonymous"
    try:
        user = db.get(User, user_id)
        if not user:
            return "buyer"
        acc = account_type_for_user(user)
        if acc == "buyer":
            # Also classify users with active listings as sellers
            has_listing = db.execute(
                text("SELECT 1 FROM listing WHERE user_id = :uid LIMIT 1"),
                {"uid": user_id},
            ).first()
            if has_listing:
                return "seller"
        return acc
    except Exception:
        return "buyer"


def link_anonymous_session_to_user(
    db: Session,
    *,
    anonymous_id: Optional[str],
    session_id: Optional[str],
    user_id: int,
    reason: str = "login",
    lookback_hours: int = 24,
) -> int:
    """
    Associate eligible prior anonymous session activity with the newly authenticated
    user record (only rows within lookback_hours where user_id IS NULL).

    Never trusts frontend user IDs: caller must pass a backend-verified user_id.
    Returns total linked event rows.
    """
    if not user_id or (not anonymous_id and not session_id):
        return 0

    cutoff = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
    account_type = resolve_account_type(db, user_id)

    clauses = []
    params = {"uid": user_id, "acct": account_type, "cut": cutoff}
    if session_id:
        clauses.append("session_id = :sid")
        params["sid"] = session_id[:64]
    if anonymous_id:
        clauses.append("anonymous_id = :aid")
        params["aid"] = anonymous_id[:64]
    match_sql = " OR ".join(clauses)

    try:
        db.execute(
            text(
                f"UPDATE analytics_session SET user_id = :uid, is_registered = TRUE, "
                f"account_type = :acct WHERE user_id IS NULL AND started_at >= :cut AND ({match_sql})"
            ),
            params,
        )
        ev_res = db.execute(
            text(
                f"UPDATE visitor_analytics_event SET user_id = :uid, account_type = :acct "
                f"WHERE user_id IS NULL AND occurred_at >= :cut AND ({match_sql})"
            ),
            params,
        )
        db.execute(
            text(
                f"UPDATE analytics_search_log SET user_id = :uid "
                f"WHERE user_id IS NULL AND searched_at >= :cut AND ({match_sql})"
            ),
            params,
        )
        linked_events = int(ev_res.rowcount or 0)

        db.add(
            AnalyticsIdentityLink(
                anonymous_id=(anonymous_id or "unknown")[:64],
                session_id=(session_id or "unknown")[:64],
                user_id=user_id,
                link_reason=reason[:32],
                linked_events_count=linked_events,
            )
        )
        db.commit()

        # Upgrade live Redis session metadata immediately so Dashboard 01/08 reflects registered status
        if session_id:
            r = session_manager._ensure_redis()
            if r is not None:
                try:
                    r.hset(
                        f"vi:session:{session_id}",
                        mapping={
                            "is_registered": "1",
                            "user_id": str(user_id),
                            "account_type": account_type,
                        },
                    )
                except Exception:
                    pass

        return linked_events
    except Exception as e:
        db.rollback()
        logger.debug(f"[VisitorIntelligence] Identity link skipped: {e}")
        return 0
