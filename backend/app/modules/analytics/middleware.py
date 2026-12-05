"""Server-side Visitor Intelligence auto-capture middleware & Prometheus live gauge sync.

Ensures 100% of real Web, Android, and iOS traffic is captured into PostgreSQL, Redis,
and Prometheus immediately — including traffic from currently deployed websites and
published mobile apps that have not yet shipped the new frontend batch SDK.

Design guarantees:
- Non-blocking: executes persistence on a bounded 2-worker ThreadPoolExecutor so
  customer API latency is unaffected and PostgreSQL's 25-connection limit is protected.
- Zero PII: derives pseudonymous anonymous_id/session_id via salted SHA-256 hashes;
  never stores raw IP addresses, emails, phones, passwords, or OTP codes.
- Zero double-counting: recognizes ``X-VI-Client: 1`` from updated web/mobile builds
  and skips client-tracked browse/view events while retaining authoritative server
  outcomes (OTP/auth, search counts, listing publishes).
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import logging
import re
import time
from typing import Any, Dict, List, Optional
import uuid

from fastapi import Request
from jose import jwt

from app.core.config import settings
from app.core.metrics import (
    ACTIVE_ANONYMOUS_VISITORS_GAUGE,
    ACTIVE_REGISTERED_VISITORS_GAUGE,
    ACTIVE_SESSIONS_GAUGE,
    ACTIVE_VISITORS_GAUGE,
)
from app.modules.analytics.event_processor import persist_events_batch
from app.modules.analytics.geoip import GeoInfo, extract_geo_from_request, parse_user_agent
from app.modules.analytics.schemas import AnalyticsEventIn
from app.modules.analytics.session_manager import session_manager
from app.utils.security_alerts import get_real_client_ip

logger = logging.getLogger(__name__)

# Bounded to 2 workers to guarantee we never starve Managed PostgreSQL (max_connections = 25)
_TELEMETRY_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="vi-telemetry")

_LISTING_DETAIL_RE = re.compile(r"^/api/v1/listings/(\d+)$")
_SHOP_DETAIL_RE = re.compile(r"^/api/v1/listings/shops/([^/]+)$")

_SKIP_PREFIXES = (
    "/metrics",
    "/health",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/api/v1/admin",
    "/api/v1/agent",
    "/api/v1/listings/images",
    "/api/v1/listings/admin",
    "/api/v1/notifications",
    "/api/v1/analytics/events",
    "/api/v1/analytics/batch",
    "/api/v1/analytics/live",
    "/api/v1/analytics/overview",
    "/api/v1/analytics/geo",
    "/api/v1/analytics/searches",
    "/api/v1/analytics/funnel",
    "/api/v1/analytics/products",
    "/api/v1/analytics/sellers",
    "/api/v1/analytics/acquisition",
    "/api/v1/analytics/retention",
    "/api/v1/analytics/privacy",
    "/api/v1/analytics/admin",
    "/api/v1/analytics/visitors",
    "/api/v1/analytics/otp",
    "/api/v1/analytics/password-resets",
    "/api/v1/analytics/emails",
    "/api/v1/analytics/webhooks",
    "/api/v1/analytics/messaging",
    "/api/v1/analytics/cities",
)


def get_request_telemetry_context(request: Request) -> dict:
    """Extract sanitized non-PII geo and device metadata from a FastAPI request."""
    geo = extract_geo_from_request(request)
    device_type, os_name, browser_name, is_bot = parse_user_agent(request.headers.get("user-agent"))
    return {
        "country": geo.country,
        "country_code": geo.country_code,
        "region": geo.region,
        "city": geo.city,
        "device_type": device_type,
        "os_name": os_name,
        "browser_name": browser_name,
        "is_bot": is_bot,
    }


def refresh_live_gauges_from_redis() -> None:
    """
    Sync Redis 5-minute active visitor & session counts into this process's Prometheus
    gauges right before /metrics is scraped. Solves cross-container (Celery vs API)
    and multi-worker uvicorn gauge drift cleanly.
    """
    try:
        snap = session_manager.get_live_snapshot()
        ACTIVE_SESSIONS_GAUGE.set(snap["active_sessions"])
        ACTIVE_REGISTERED_VISITORS_GAUGE.set(snap["registered_visitors"])
        ACTIVE_ANONYMOUS_VISITORS_GAUGE.set(snap["anonymous_visitors"])
        for plat in ("web", "android", "ios"):
            ACTIVE_VISITORS_GAUGE.labels(platform=plat).set(snap["by_platform"].get(plat, 0))
    except Exception:
        pass


def _detect_platform(request: Request, os_name: str) -> str:
    explicit = (request.headers.get("x-platform") or request.headers.get("x-app-platform") or "").strip().lower()
    if explicit in ("web", "android", "ios"):
        return explicit

    origin = (request.headers.get("origin") or "").lower()
    ua = (request.headers.get("user-agent") or "").lower()
    x_requested_with = (request.headers.get("x-requested-with") or "").lower()

    if "com.suqafuran" in x_requested_with or "capacitor" in ua or "suqafuran" in ua or origin.startswith("capacitor://"):
        return "ios" if os_name == "iOS" else "android"
    if origin in ("http://localhost", "https://localhost") and os_name in ("Android", "iOS"):
        return "ios" if os_name == "iOS" else "android"
    return "web"


def _extract_user_id_from_jwt(request: Request) -> Optional[int]:
    """Decode Bearer JWT subject without a DB round-trip (best-effort)."""
    auth = request.headers.get("authorization") or ""
    if not auth.lower().startswith("bearer "):
        return None
    token = auth[7:].strip()
    if not token:
        return None
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
        sub = payload.get("sub")
        return int(sub) if sub is not None and str(sub).isdigit() else None
    except Exception:
        return None


def _derive_pseudonymous_ids(request: Request, user_id: Optional[int]) -> tuple[str, str]:
    """
    Use client-provided Visitor Intelligence IDs when present; otherwise derive
    privacy-safe salted hashes (zero raw IP stored) with a 30-minute sliding session window.
    """
    hdr_anon = (request.headers.get("x-vi-anon-id") or "").strip()
    hdr_sess = (request.headers.get("x-vi-session-id") or "").strip()
    if len(hdr_anon) >= 6 and len(hdr_sess) >= 6:
        return hdr_anon[:64], hdr_sess[:64]

    salt = (settings.SECRET_KEY or "suqafuran")[:16]
    ip = get_real_client_ip(request) or "unknown"
    ua = (request.headers.get("user-agent") or "")[:120]
    identity_seed = f"u:{user_id}" if user_id else f"ip:{ip}|ua:{ua}"
    anon_hash = hashlib.sha256(f"{salt}|{identity_seed}".encode()).hexdigest()[:16]
    bucket_30m = int(time.time() // 1800)
    sess_hash = hashlib.sha256(f"{salt}|{anon_hash}|{bucket_30m}".encode()).hexdigest()[:16]
    return f"srv_{anon_hash}", f"sess_{sess_hash}"


def _safe_int(val: Any) -> Optional[int]:
    if val is None:
        return None
    try:
        return int(str(val).strip())
    except (ValueError, TypeError):
        return None


def _submit_events(
    events: List[AnalyticsEventIn],
    *,
    user_id: Optional[int],
    geo: GeoInfo,
    device_type: str,
    os_name: str,
    browser_name: str,
    client_ip: Optional[str] = None,
) -> None:
    if not events:
        return
    try:
        _TELEMETRY_EXECUTOR.submit(
            persist_events_batch,
            events,
            authenticated_user_id=user_id,
            geo=geo,
            device_type=device_type,
            os_name=os_name,
            browser_name=browser_name,
            client_ip=client_ip,
        )
    except Exception as e:
        logger.debug(f"[VisitorIntelligence] Telemetry submit skipped: {e}")


def record_server_search(
    request: Request,
    *,
    query: str,
    results_count: int,
    category: Optional[str] = None,
) -> None:
    """Record an authoritative server-side search event with exact result count."""
    clean_q = (query or "").strip()
    if not clean_q:
        return
    geo = extract_geo_from_request(request)
    device_type, os_name, browser_name, is_bot = parse_user_agent(request.headers.get("user-agent"))
    if is_bot:
        return

    user_id = _extract_user_id_from_jwt(request)
    anon_id, sess_id = _derive_pseudonymous_ids(request, user_id)
    platform = _detect_platform(request, os_name)
    now = datetime.now(timezone.utc)
    # Deduplicate identical query within 10s for the same session (e.g., instant typeahead bursts)
    bucket_10s = int(time.time() // 10)
    eid = "srch_" + hashlib.sha256(f"{sess_id}|{clean_q.lower()}|{bucket_10s}".encode()).hexdigest()[:24]

    ev = AnalyticsEventIn(
        event_id=eid,
        event_name="search_no_results" if results_count == 0 else "search_results",
        session_id=sess_id,
        anonymous_id=anon_id,
        user_id=user_id,
        platform=platform,
        timestamp=now,
        page_url=str(request.url.path),
        event_properties={
            "query": clean_q[:200],
            "results_count": max(0, int(results_count)),
            "category": category,
            "source": "server",
        },
        referrer=request.headers.get("referer"),
    )
    _submit_events(
        [ev],
        user_id=user_id,
        geo=geo,
        device_type=device_type,
        os_name=os_name,
        browser_name=browser_name,
        client_ip=get_real_client_ip(request),
    )


def capture_http_telemetry(
    request: Request,
    status_code: int,
    response_content_length: Optional[str] = None,
) -> None:
    """
    Lightweight post-response hook called from FastAPI's HTTP middleware.
    Automatically records live sessions, geo, product views, searches, auth/OTP funnel,
    legacy tracking calls, and seller/buyer actions without adding response latency.
    """
    method = request.method.upper()
    if method in ("OPTIONS", "HEAD"):
        return

    path = request.url.path
    if not path.startswith("/api/v1/") or path.startswith(_SKIP_PREFIXES):
        return

    ua = request.headers.get("user-agent")
    device_type, os_name, browser_name, is_bot = parse_user_agent(ua)
    if is_bot:
        return

    geo = extract_geo_from_request(request)
    user_id = _extract_user_id_from_jwt(request)
    anon_id, sess_id = _derive_pseudonymous_ids(request, user_id)
    platform = _detect_platform(request, os_name)
    has_vi_client = request.headers.get("x-vi-client") == "1"
    referrer = request.headers.get("referer")
    qp = request.query_params
    now = datetime.now(timezone.utc)
    bucket_60s = int(time.time() // 60)

    def _make_event(
        name: str,
        props: Optional[Dict[str, Any]] = None,
        *,
        dedup_key: Optional[str] = None,
        page_url: Optional[str] = None,
    ) -> AnalyticsEventIn:
        if dedup_key:
            eid = "srv_" + hashlib.sha256(f"{sess_id}|{name}|{dedup_key}".encode()).hexdigest()[:24]
        else:
            eid = str(uuid.uuid4())
        return AnalyticsEventIn(
            event_id=eid,
            event_name=name,
            session_id=sess_id,
            anonymous_id=anon_id,
            user_id=user_id,
            platform=platform,
            timestamp=now,
            page_url=page_url or path,
            event_properties=props or {},
            utm_source=qp.get("utm_source"),
            utm_medium=qp.get("utm_medium"),
            utm_campaign=qp.get("utm_campaign"),
            referrer=referrer,
        )

    events: List[AnalyticsEventIn] = []

    # ── 1. Authoritative Auth, Registration & OTP Verification Funnel (always capture) ──
    if method == "POST" and path.startswith("/api/v1/auth/"):
        if path in ("/api/v1/auth/signup", "/api/v1/auth/signup-phone"):
            auth_method = "phone" if "phone" in path else "email"
            events.append(_make_event("sign_up_started", {"method": auth_method, "source": "server"}))
            events.append(_make_event("registration_details_submitted", {"method": auth_method, "source": "server"}))
            if status_code < 400:
                events.append(_make_event("verification_delivered", {"method": auth_method, "source": "server"}))
            else:
                events.append(_make_event("verification_failed", {"method": auth_method, "http_status": status_code, "source": "server"}))
        elif path in ("/api/v1/auth/request-otp", "/api/v1/auth/request-phone-otp"):
            auth_method = "phone" if "phone" in path else "email"
            events.append(_make_event("verification_started", {"method": auth_method, "source": "server"}))
            if status_code < 400:
                events.append(_make_event("verification_delivered", {"method": auth_method, "source": "server"}))
            else:
                events.append(_make_event("verification_failed", {"method": auth_method, "http_status": status_code, "source": "server"}))
        elif path in ("/api/v1/auth/verify-otp", "/api/v1/auth/verify-phone-otp"):
            auth_method = "phone" if "phone" in path else "email"
            if status_code < 400:
                events.append(_make_event("verification_completed", {"method": auth_method, "source": "server"}))
                events.append(_make_event("sign_up_completed", {"method": auth_method, "source": "server"}))
            else:
                events.append(_make_event("verification_failed", {"method": auth_method, "http_status": status_code, "source": "server"}))

    elif method == "POST" and path.startswith("/api/v1/login") and status_code < 400:
        events.append(_make_event("login", {"source": "server"}))

    # ── 2. Legacy Frontend Analytics Track Bridge (for already-deployed web/mobile builds) ──
    elif method == "POST" and path.startswith("/api/v1/analytics/track/") and status_code < 400:
        if path == "/api/v1/analytics/track/item-view":
            lid = _safe_int(qp.get("listing_id"))
            if lid and not has_vi_client:
                events.append(_make_event("view_item", {"listing_id": lid, "source": "legacy_track"}, dedup_key=f"item:{lid}:{bucket_60s}", page_url=f"/product/{lid}"))
        elif path == "/api/v1/analytics/track/shop-view":
            sid = _safe_int(qp.get("shop_owner_id"))
            if sid and not has_vi_client:
                events.append(_make_event("page_view", {"shop_id": sid, "source": "legacy_track"}, dedup_key=f"shop:{sid}:{bucket_60s}", page_url=f"/shop/{sid}"))
        elif path == "/api/v1/analytics/track/search":
            q = (qp.get("query") or "").strip()
            if q and not has_vi_client:
                rc = _safe_int(qp.get("result_count")) or 0
                events.append(
                    _make_event(
                        "search_no_results" if rc == 0 else "search_results",
                        {
                            "query": q[:200],
                            "results_count": rc,
                            "category": qp.get("category_filter") or None,
                            "source": "legacy_track",
                        },
                        dedup_key=f"q:{q.lower()}:{int(time.time() // 10)}",
                        page_url="/search",
                    )
                )
        elif path == "/api/v1/analytics/track/click" and not has_vi_client:
            ev_type = (qp.get("event_type") or "").lower()
            lid = _safe_int(qp.get("listing_id"))
            sid = _safe_int(qp.get("shop_id"))
            if any(k in ev_type for k in ("contact", "whatsapp", "phone", "call", "chat", "message", "inquiry")):
                events.append(_make_event("contact_seller", {"listing_id": lid, "shop_id": sid, "contact_method": ev_type or "click", "source": "legacy_track"}))
            elif "share" in ev_type:
                events.append(_make_event("share_item", {"listing_id": lid, "shop_id": sid, "source": "legacy_track"}))
            elif "fav" in ev_type or "save" in ev_type:
                events.append(_make_event("favorite_item", {"listing_id": lid, "shop_id": sid, "source": "legacy_track"}))
        elif path == "/api/v1/analytics/track/conversion" and not has_vi_client:
            stage = (qp.get("stage") or "").lower()
            lid = _safe_int(qp.get("listing_id"))
            sid = _safe_int(qp.get("shop_id"))
            if "purchase" in stage or "order" in stage or "complete" in stage:
                events.append(_make_event("purchase", {"listing_id": lid, "shop_id": sid, "source": "legacy_track"}))
            elif "checkout" in stage:
                events.append(_make_event("begin_checkout", {"listing_id": lid, "shop_id": sid, "source": "legacy_track"}))
            elif "cart" in stage:
                events.append(_make_event("add_to_cart", {"listing_id": lid, "shop_id": sid, "source": "legacy_track"}))

    # ── 3. Authoritative Marketplace Mutations (Seller & Buyer actions) ──
    elif method == "POST" and status_code < 400:
        if path in ("/api/v1/listings", "/api/v1/listings/"):
            events.append(_make_event("listing_published", {"source": "server"}))
        elif path.startswith("/api/v1/listings/upload"):
            events.append(_make_event("listing_image_uploaded", {"source": "server"}, dedup_key=f"upload:{bucket_60s}"))
        elif path.startswith("/api/v1/favorites") and not has_vi_client:
            events.append(_make_event("favorite_item", {"source": "server"}))
        elif (path.startswith("/api/v1/conversations") or path.startswith("/api/v1/messages") or path.startswith("/api/v1/interactions")) and not has_vi_client:
            events.append(_make_event("contact_seller", {"source": "server"}))
        elif (path.startswith("/api/v1/payments") or path.startswith("/api/v1/checkout")) and not has_vi_client:
            events.append(_make_event("begin_checkout", {"source": "server"}))

    # ── 4. Public Browsing / Discovery (for existing live clients without X-VI-Client) ──
    elif method == "GET" and status_code < 400 and not has_vi_client:
        m_listing = _LISTING_DETAIL_RE.match(path)
        if m_listing:
            lid = int(m_listing.group(1))
            events.append(
                _make_event(
                    "view_item",
                    {"listing_id": lid, "source": "server"},
                    dedup_key=f"item:{lid}:{bucket_60s}",
                    page_url=f"/product/{lid}",
                )
            )
        elif path in ("/api/v1/listings", "/api/v1/listings/"):
            q = (qp.get("q") or qp.get("search") or "").strip()
            cat = qp.get("category_id")
            if q:
                # Empty JSON array "[]" is exactly 2 bytes (below GZip minimum_size=1000)
                is_empty = response_content_length == "2"
                events.append(
                    _make_event(
                        "search_no_results" if is_empty else "search_results",
                        {
                            "query": q[:200],
                            "results_count": 0 if is_empty else 1,
                            "category": str(cat)[:100] if cat else None,
                            "source": "server",
                        },
                        dedup_key=f"q:{q.lower()}:{int(time.time() // 10)}",
                        page_url="/search",
                    )
                )
            elif cat:
                events.append(
                    _make_event(
                        "view_category",
                        {"category": str(cat)[:100], "source": "server"},
                        dedup_key=f"cat:{cat}:{bucket_60s}",
                        page_url=f"/category/{cat}",
                    )
                )
            else:
                events.append(
                    _make_event(
                        "page_view",
                        {"source": "server"},
                        dedup_key=f"browse:/:{bucket_60s}",
                        page_url="/",
                    )
                )
        elif _SHOP_DETAIL_RE.match(path):
            slug = _SHOP_DETAIL_RE.match(path).group(1)
            events.append(
                _make_event(
                    "page_view",
                    {"shop_slug": slug[:80], "source": "server"},
                    dedup_key=f"shop:{slug}:{bucket_60s}",
                    page_url=f"/shops/{slug}",
                )
            )
        elif path in ("/api/v1/listings/shops", "/api/v1/listings/categories"):
            events.append(
                _make_event(
                    "page_view",
                    {"source": "server"},
                    dedup_key=f"path:{path}:{bucket_60s}",
                    page_url="/shops" if "shops" in path else "/categories",
                )
            )
        elif path == "/api/v1/listings/me" or path.startswith("/api/v1/seller"):
            events.append(
                _make_event(
                    "page_view",
                    {"section": "seller_dashboard", "source": "server"},
                    dedup_key=f"member:seller:{bucket_60s}",
                    page_url="/seller/dashboard",
                )
            )
        elif path.startswith("/api/v1/orders") or path.startswith("/api/v1/deals"):
            events.append(
                _make_event(
                    "page_view",
                    {"section": "orders", "source": "server"},
                    dedup_key=f"member:orders:{bucket_60s}",
                    page_url="/orders",
                )
            )
        elif path.startswith("/api/v1/favorites"):
            events.append(
                _make_event(
                    "page_view",
                    {"section": "favorites", "source": "server"},
                    dedup_key=f"member:favorites:{bucket_60s}",
                    page_url="/favorites",
                )
            )
        elif path.startswith("/api/v1/cart"):
            events.append(
                _make_event(
                    "page_view",
                    {"section": "cart", "source": "server"},
                    dedup_key=f"member:cart:{bucket_60s}",
                    page_url="/cart",
                )
            )
        elif path.startswith("/api/v1/wallet") or path.startswith("/api/v1/subscriptions"):
            events.append(
                _make_event(
                    "page_view",
                    {"section": "account_billing", "source": "server"},
                    dedup_key=f"member:billing:{bucket_60s}",
                    page_url="/account/billing",
                )
            )
        else:
            # Any other active visitor/member API call (e.g., messages polling, banners, profile)
            # keeps the 5-min Redis live session & analytics_session active (1x per 60s)
            events.append(
                _make_event(
                    "heartbeat",
                    {"endpoint": path[:120], "source": "server"},
                    dedup_key=f"hb:{bucket_60s}",
                    page_url=path,
                )
            )

    if events:
        _submit_events(
            events,
            user_id=user_id,
            geo=geo,
            device_type=device_type,
            os_name=os_name,
            browser_name=browser_name,
            client_ip=get_real_client_ip(request),
        )
