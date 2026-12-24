"""Event validation, enrichment, deduplication, persistence, and live stream publishing."""

from datetime import datetime, timedelta, timezone
import logging
from typing import Any, Dict, List, Optional, Tuple

from fastapi import Request
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from app.core.metrics import (
    ACTIVE_SESSIONS_GAUGE,
    ACTIVE_VISITORS_GAUGE,
    ANALYTICS_EVENTS_TOTAL,
    FRONTEND_ERRORS_TOTAL,
    REGISTRATION_FUNNEL_TOTAL,
    SEARCH_QUERIES_TOTAL,
    VERIFICATION_EVENTS_TOTAL,
    ZERO_RESULT_SEARCHES_TOTAL,
)
from app.db.session import Session as DbSession, engine
from app.modules.analytics.geoip import (
    GeoInfo,
    classify_traffic_channel,
    enrich_city_geolocation,
    extract_geo_from_request,
    parse_user_agent,
)
from app.modules.analytics.identity import human_activity_from_event, resolve_account_type
from app.modules.analytics.models import (
    AnalyticsAttributionTouch,
    AnalyticsEvent,
    AnalyticsSearchLog,
    AnalyticsSession,
)
from app.modules.analytics.schemas import AnalyticsEventIn
from app.modules.analytics.session_manager import session_manager

logger = logging.getLogger(__name__)

REGISTRATION_STAGE_EVENTS = frozenset({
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
})

HUMAN_ACTIVITY_LABELS = {
    "session_start": "Visitor opened marketplace",
    "page_view": "Visitor browsed a page",
    "view_category": "Visitor opened a category",
    "search": "Visitor searched for a product",
    "search_no_results": "Visitor hit a zero-result search",
    "view_item": "Visitor viewed a listing",
    "listing_viewed": "Visitor viewed a listing",
    "favorite_item": "Visitor favourited a listing",
    "share_item": "Visitor shared a listing",
    "contact_seller": "Visitor contacted a seller",
    "add_to_cart": "Visitor added an item to cart",
    "begin_checkout": "Visitor started checkout",
    "purchase": "Order inquiry / purchase recorded",
    "sign_up_started": "Visitor started registration",
    "sign_up_completed": "Visitor completed registration",
    "login": "Member logged in",
    "shop_created": "Seller created a shop",
    "listing_published": "Seller published a listing",
}


def _safe_int(val: Any) -> Optional[int]:
    if val is None or isinstance(val, bool):
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None


def _build_live_feed_item(
    event: AnalyticsEventIn,
    geo: GeoInfo,
    device_type: str,
    is_registered: bool,
    occurred_at: datetime,
) -> Dict[str, Any]:
    """Build strictly anonymized live activity feed payload (zero PII)."""
    label = HUMAN_ACTIVITY_LABELS.get(event.event_name, f"Visitor event: {event.event_name}")
    props = event.event_properties or {}
    context: Dict[str, Any] = {}
    if event.event_name in ("search", "search_results", "search_no_results") and props.get("query"):
        context["query"] = str(props["query"])[:80]
        if props.get("results_count") is not None:
            context["results_count"] = _safe_int(props.get("results_count"))
    if props.get("category"):
        context["category"] = str(props["category"])[:64]
    if props.get("listing_id") or props.get("item_id"):
        context["listing_id"] = _safe_int(props.get("listing_id") or props.get("item_id"))
    if props.get("shop_id"):
        context["shop_id"] = _safe_int(props.get("shop_id"))

    # Short anonymized visitor badge (first 8 chars of anonymous_id)
    anon_tag = f"visitor_{event.anonymous_id[:8]}"
    location_label = f"{geo.city}, {geo.country}" if geo.city else geo.country

    return {
        "event_id": event.event_id,
        "event_name": event.event_name,
        "summary": label,
        "visitor_tag": anon_tag,
        "visitor_type": "registered" if is_registered else "anonymous",
        "platform": event.platform,
        "device_type": device_type,
        "country": geo.country,
        "city": geo.city,
        "location": location_label,
        "page": event.page_url or event.screen_name or "/",
        "context": context,
        "timestamp": occurred_at.isoformat(),
    }


def extract_request_context(request: Request) -> Tuple[GeoInfo, str, str, str, bool]:
    geo = extract_geo_from_request(request)
    device_type, os_name, browser_name, is_bot = parse_user_agent(request.headers.get("user-agent"))
    if not is_bot:
        from app.modules.analytics.geoip import is_suspicious_request
        is_bot = is_suspicious_request(request)
    return geo, device_type, os_name, browser_name, is_bot


def _is_internal_test_traffic(client_ip: Optional[str], page_url: Optional[str], explicit_test: bool) -> bool:
    """Detect internal staff/testing traffic from configurable rules rather than hardcoded values."""
    if explicit_test:
        return True
    try:
        from app.core.config import settings
        internal_ips = {ip.strip() for ip in (settings.ANALYTICS_INTERNAL_IPS or "").split(",") if ip.strip()}
        if client_ip and client_ip.strip() in internal_ips:
            return True
        internal_domains = [d.strip().lower() for d in (settings.ANALYTICS_INTERNAL_DOMAINS or "").split(",") if d.strip()]
        if page_url and any(dom in page_url.lower() for dom in internal_domains):
            return True
    except Exception:
        pass
    return False


def persist_events_batch(
    events: List[AnalyticsEventIn],
    *,
    authenticated_user_id: Optional[int],
    geo: GeoInfo,
    device_type: str,
    os_name: str,
    browser_name: str,
    client_ip: Optional[str] = None,
    is_bot: bool = False,
) -> Tuple[int, int]:
    """
    Synchronously persist a validated batch of events using a fresh DB session
    (invoked inside FastAPI BackgroundTasks so customer requests are never blocked).
    Returns (persisted_count, deduplicated_count).
    """
    persisted = 0
    deduplicated = 0
    now = datetime.now(timezone.utc)

    # Background server-side city enrichment (non-blocking, cached 24h in Redis/memory)
    if client_ip:
        geo = enrich_city_geolocation(geo, client_ip)

    with DbSession(engine) as db:
        resolved_account_type = resolve_account_type(db, authenticated_user_id) if authenticated_user_id else "anonymous"
        for ev in events:
            # Skip internal admin/agent dashboards from visitor metrics
            if ev.page_url and (ev.page_url.startswith("/admin") or ev.page_url.startswith("/agent")):
                continue

            if session_manager.is_duplicate_event(ev.event_id):
                deduplicated += 1
                continue

            # Authenticated user ID from JWT always takes precedence over client payload
            effective_user_id = authenticated_user_id if authenticated_user_id is not None else None
            is_registered = effective_user_id is not None
            occurred_at = ev.timestamp or now

            # Clamp absurd client clock drift (>24h future or >30d past)
            if occurred_at > now + timedelta(hours=24) or occurred_at < now - timedelta(days=30):
                occurred_at = now

            channel, ref_host = classify_traffic_channel(ev.utm_source, ev.utm_medium, ev.referrer)
            props = ev.event_properties or {}
            listing_id = _safe_int(props.get("listing_id") or props.get("item_id"))
            shop_id = _safe_int(props.get("shop_id") or props.get("seller_id"))
            category_name = str(props.get("category") or props.get("item_category") or "").strip()[:100] or None

            # Effective geolocation: trusted server GeoIP always takes priority
            eff_country = geo.country
            eff_city = geo.city or "Unknown City"
            if geo.trusted_source == "none" and ev.country:
                eff_country = ev.country[:64]
                eff_city = (ev.city[:64] if ev.city else None) or "Unknown City"

            is_search_ev = ev.event_name in ("search", "search_results", "search_no_results")
            is_product_view_ev = ev.event_name in ("view_item", "listing_viewed")
            activity_label = human_activity_from_event(ev.event_name)
            effective_is_test = _is_internal_test_traffic(client_ip, ev.page_url, ev.is_test)
            eff_campaign_id = ev.campaign_id or (str(props.get("campaign_id"))[:120] if props.get("campaign_id") else None) or ev.utm_campaign
            first_src = ev.first_touch_source or ev.utm_source or channel
            first_med = ev.first_touch_medium or ev.utm_medium
            first_camp = ev.first_touch_campaign or ev.utm_campaign
            last_src = ev.last_touch_source or ev.utm_source or channel
            last_med = ev.last_touch_medium or ev.utm_medium
            last_camp = ev.last_touch_campaign or ev.utm_campaign

            try:
                # 1. Upsert session row
                sess = db.get(AnalyticsSession, ev.session_id)
                if sess is None:
                    # Determine returning visitor from historical sessions for this anonymous_id
                    prior = db.exec(
                        select(AnalyticsSession.session_id)
                        .where(AnalyticsSession.anonymous_id == ev.anonymous_id)
                        .limit(1)
                    ).first()
                    is_returning = bool(prior or ev.is_returning)

                    sess = AnalyticsSession(
                        session_id=ev.session_id,
                        anonymous_id=ev.anonymous_id,
                        user_id=effective_user_id,
                        is_returning=is_returning,
                        is_registered=is_registered,
                        account_type=resolved_account_type,
                        current_activity=activity_label,
                        platform=ev.platform,
                        device_type=device_type,
                        os_name=os_name,
                        browser_name=browser_name,
                        app_version=ev.application_version,
                        country=eff_country,
                        country_code=geo.country_code,
                        region=geo.region,
                        city=eff_city,
                        latitude=geo.latitude,
                        longitude=geo.longitude,
                        traffic_channel=channel,
                        utm_source=ev.utm_source,
                        utm_medium=ev.utm_medium,
                        utm_campaign=ev.utm_campaign,
                        utm_content=ev.utm_content,
                        utm_term=ev.utm_term,
                        campaign_id=eff_campaign_id,
                        first_touch_source=first_src,
                        first_touch_medium=first_med,
                        first_touch_campaign=first_camp,
                        last_touch_source=last_src,
                        last_touch_medium=last_med,
                        last_touch_campaign=last_camp,
                        referrer_host=ref_host,
                        landing_page=ev.page_url or ev.screen_name,
                        last_page=ev.page_url or ev.screen_name,
                        page_views=1 if ev.event_name == "page_view" else 0,
                        event_count=1,
                        searches_count=1 if is_search_ev else 0,
                        products_viewed_count=1 if is_product_view_ev else 0,
                        started_at=occurred_at,
                        last_seen_at=occurred_at,
                        duration_seconds=0,
                        is_test=effective_is_test,
                        is_bot=is_bot,
                    )
                    db.add(sess)
                else:
                    if effective_user_id and not sess.user_id:
                        sess.user_id = effective_user_id
                        sess.is_registered = True
                        sess.account_type = resolved_account_type
                    if effective_is_test:
                        sess.is_test = True
                    if is_bot:
                        sess.is_bot = True
                    if ev.utm_source or ev.last_touch_source or ev.utm_campaign:
                        sess.last_touch_source = last_src
                        sess.last_touch_medium = last_med
                        sess.last_touch_campaign = last_camp
                        if eff_campaign_id:
                            sess.campaign_id = eff_campaign_id
                    if ev.event_name != "heartbeat":
                        sess.current_activity = activity_label
                    if (not sess.city or sess.city == "Unknown City") and eff_city != "Unknown City":
                        sess.city = eff_city
                        sess.region = geo.region or sess.region
                        sess.latitude = geo.latitude if geo.latitude is not None else sess.latitude
                        sess.longitude = geo.longitude if geo.longitude is not None else sess.longitude
                    if ev.page_url or ev.screen_name:
                        sess.last_page = ev.page_url or ev.screen_name
                    if ev.event_name == "page_view":
                        sess.page_views += 1
                    if is_search_ev:
                        sess.searches_count = (sess.searches_count or 0) + 1
                    if is_product_view_ev:
                        sess.products_viewed_count = (sess.products_viewed_count or 0) + 1
                    sess.event_count += 1
                    sess_last = sess.last_seen_at.replace(tzinfo=timezone.utc) if sess.last_seen_at.tzinfo is None else sess.last_seen_at
                    sess_start = sess.started_at.replace(tzinfo=timezone.utc) if sess.started_at.tzinfo is None else sess.started_at
                    if occurred_at > sess_last:
                        sess.last_seen_at = occurred_at
                        sess_last = occurred_at
                    sess.duration_seconds = max(
                        0, int((sess_last - sess_start).total_seconds())
                    )
                    if ev.event_name == "session_end":
                        sess.ended_at = occurred_at
                    db.add(sess)

                # 2. Insert idempotent event row
                row = AnalyticsEvent(
                    event_id=ev.event_id,
                    event_name=ev.event_name,
                    session_id=ev.session_id,
                    anonymous_id=ev.anonymous_id,
                    user_id=effective_user_id,
                    platform=ev.platform,
                    device_type=device_type,
                    os_name=os_name,
                    browser_name=browser_name,
                    app_version=ev.application_version,
                    page_url=ev.page_url,
                    screen_name=ev.screen_name,
                    country=eff_country,
                    country_code=geo.country_code,
                    region=geo.region,
                    city=eff_city,
                    latitude=geo.latitude,
                    longitude=geo.longitude,
                    traffic_channel=sess.traffic_channel,
                    utm_source=sess.utm_source,
                    utm_medium=sess.utm_medium,
                    utm_campaign=sess.utm_campaign,
                    listing_id=listing_id,
                    category_name=category_name,
                    shop_id=shop_id,
                    account_type=sess.account_type,
                    source=(ev.source or props.get("source") or "web_sdk")[:32],
                    campaign_id=ev.campaign_id or (str(props.get("campaign_id"))[:120] if props.get("campaign_id") else None),
                    email_event_id=ev.email_event_id,
                    message_id=ev.message_id or _safe_int(props.get("message_id")),
                    conversation_id=ev.conversation_id or _safe_int(props.get("conversation_id")),
                    sender_user_id=ev.sender_user_id or _safe_int(props.get("sender_user_id")),
                    recipient_user_id=ev.recipient_user_id or _safe_int(props.get("recipient_user_id")),
                    delivery_status=ev.delivery_status or (str(props.get("delivery_status"))[:32] if props.get("delivery_status") else None),
                    event_properties=props,
                    occurred_at=occurred_at,
                    received_at=now,
                    is_test=effective_is_test,
                )
                db.add(row)

                # 2b. Record / update first-touch & last-touch attribution trail (resilient if pre-migration)
                if not effective_is_test and not is_bot:
                    try:
                        with db.no_autoflush, db.begin_nested():
                            existing_first = db.exec(
                                select(AnalyticsAttributionTouch).where(
                                    AnalyticsAttributionTouch.anonymous_id == ev.anonymous_id,
                                    AnalyticsAttributionTouch.touch_type == "first",
                                )
                            ).first()
                            if existing_first is None:
                                db.add(
                                    AnalyticsAttributionTouch(
                                        anonymous_id=ev.anonymous_id,
                                        session_id=ev.session_id,
                                        user_id=effective_user_id,
                                        touch_type="first",
                                        channel=channel,
                                        utm_source=first_src,
                                        utm_medium=first_med,
                                        utm_campaign=first_camp,
                                        utm_content=ev.utm_content,
                                        utm_term=ev.utm_term,
                                        campaign_id=eff_campaign_id,
                                        landing_page=ev.page_url or ev.screen_name,
                                        referrer_host=ref_host,
                                        country=eff_country,
                                        city=eff_city,
                                        occurred_at=occurred_at,
                                    )
                                )
                            elif effective_user_id and existing_first.user_id is None:
                                existing_first.user_id = effective_user_id
                                db.add(existing_first)

                            if ev.utm_source or ev.utm_campaign or ev.last_touch_source or ev.referrer:
                                existing_last = db.exec(
                                    select(AnalyticsAttributionTouch).where(
                                        AnalyticsAttributionTouch.anonymous_id == ev.anonymous_id,
                                        AnalyticsAttributionTouch.touch_type == "last",
                                    )
                                ).first()
                                if existing_last is None:
                                    db.add(
                                        AnalyticsAttributionTouch(
                                            anonymous_id=ev.anonymous_id,
                                            session_id=ev.session_id,
                                            user_id=effective_user_id,
                                            touch_type="last",
                                            channel=channel,
                                            utm_source=last_src,
                                            utm_medium=last_med,
                                            utm_campaign=last_camp,
                                            utm_content=ev.utm_content,
                                            utm_term=ev.utm_term,
                                            campaign_id=eff_campaign_id,
                                            landing_page=ev.page_url or ev.screen_name,
                                            referrer_host=ref_host,
                                            country=eff_country,
                                            city=eff_city,
                                            occurred_at=occurred_at,
                                        )
                                    )
                                else:
                                    existing_last.session_id = ev.session_id
                                    if effective_user_id:
                                        existing_last.user_id = effective_user_id
                                    existing_last.channel = channel
                                    existing_last.utm_source = last_src
                                    existing_last.utm_medium = last_med
                                    existing_last.utm_campaign = last_camp
                                    existing_last.utm_content = ev.utm_content or existing_last.utm_content
                                    existing_last.utm_term = ev.utm_term or existing_last.utm_term
                                    existing_last.campaign_id = eff_campaign_id or existing_last.campaign_id
                                    existing_last.occurred_at = occurred_at
                                    db.add(existing_last)
                    except Exception:
                        pass

            # 3. Dedicated Search Intelligence persistence & attribution
                if ev.event_name in ("search", "search_results", "search_no_results"):
                    query_raw = str(props.get("query") or props.get("search_term") or "").strip()[:200]
                    if query_raw:
                        results_count = _safe_int(props.get("results_count") or props.get("search_results_count"))
                        if results_count is None:
                            results_count = 0 if ev.event_name == "search_no_results" else 0
                        is_zero = results_count == 0 or ev.event_name == "search_no_results"
                        is_low = 1 <= results_count <= 3
                        search_row = AnalyticsSearchLog(
                            event_id=ev.event_id,
                            session_id=ev.session_id,
                            anonymous_id=ev.anonymous_id,
                            user_id=effective_user_id,
                            platform=ev.platform,
                            query_raw=query_raw,
                            query_normalized=query_raw.lower(),
                            selected_category=category_name,
                            results_count=results_count,
                            is_zero_result=is_zero,
                            is_low_result=is_low,
                            country=eff_country,
                            city=eff_city,
                            searched_at=occurred_at,
                            is_test=ev.is_test,
                        )
                        db.add(search_row)
                        if not ev.is_test:
                            SEARCH_QUERIES_TOTAL.labels(
                                platform=ev.platform,
                                has_results="false" if is_zero else "true",
                            ).inc()
                            if is_zero:
                                ZERO_RESULT_SEARCHES_TOTAL.labels(platform=ev.platform).inc()

                elif ev.event_name in ("view_item", "listing_viewed", "contact_seller"):
                    # Attribute product view / seller contact to the most recent search in this session (last 15 min)
                    recent_search = db.exec(
                        select(AnalyticsSearchLog)
                        .where(
                            AnalyticsSearchLog.session_id == ev.session_id,
                            AnalyticsSearchLog.searched_at >= occurred_at - timedelta(minutes=15),
                        )
                        .order_by(AnalyticsSearchLog.searched_at.desc())
                        .limit(1)
                    ).first()
                    if recent_search:
                        recent_search.clicked_result = True
                        if ev.event_name in ("view_item", "listing_viewed"):
                            recent_search.opened_product = True
                        if ev.event_name == "contact_seller":
                            recent_search.contacted_seller = True
                        db.add(recent_search)

                db.commit()
                persisted += 1
            except IntegrityError:
                db.rollback()
                deduplicated += 1
                continue
            except Exception as e:
                db.rollback()
                logger.warning(f"[VisitorIntelligence] Event persist error ({ev.event_name}): {e}")
                continue

            # 4. Update Redis live session & Prometheus metrics (strictly skip test data)
            if not ev.is_test:
                if ev.event_name == "session_end":
                    session_manager.end_session(ev.session_id)
                else:
                    session_manager.touch_session(
                        session_id=ev.session_id,
                        anonymous_id=ev.anonymous_id,
                        platform=ev.platform,
                        country=eff_country,
                        city=eff_city,
                        device_type=device_type,
                        is_returning=sess.is_returning,
                        is_registered=sess.is_registered,
                        page_url=ev.page_url or ev.screen_name,
                        traffic_channel=sess.traffic_channel,
                    )

                ANALYTICS_EVENTS_TOTAL.labels(event_name=ev.event_name, platform=ev.platform).inc()

                if ev.event_name in REGISTRATION_STAGE_EVENTS:
                    REGISTRATION_FUNNEL_TOTAL.labels(stage=ev.event_name, platform=ev.platform).inc()

                if ev.event_name.startswith("verification_"):
                    outcome = ev.event_name.replace("verification_", "")
                    VERIFICATION_EVENTS_TOTAL.labels(outcome=outcome, platform=ev.platform).inc()

                if ev.event_name == "frontend_error":
                    err_type = str(props.get("error_type") or "runtime")[:48]
                    FRONTEND_ERRORS_TOTAL.labels(platform=ev.platform, error_type=err_type).inc()

                if ev.event_name != "heartbeat":
                    feed_item = _build_live_feed_item(
                        ev,
                        GeoInfo(country=eff_country, city=eff_city),
                        device_type,
                        sess.is_registered,
                        occurred_at,
                    )
                    session_manager.push_live_activity(feed_item)

    # Refresh active visitor gauges cleanly after batch
    try:
        snap = session_manager.get_live_snapshot()
        ACTIVE_SESSIONS_GAUGE.set(snap["active_sessions"])
        for plat, count in snap["by_platform"].items():
            ACTIVE_VISITORS_GAUGE.labels(platform=plat).set(count)
    except Exception:
        pass

    return persisted, deduplicated
