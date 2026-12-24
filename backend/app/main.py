import warnings
warnings.filterwarnings("ignore", category=UserWarning, module="pydantic.*")
warnings.filterwarnings("ignore", message=".*shadows an attribute in parent.*")

from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.middleware.gzip import GZipMiddleware
from slowapi.errors import RateLimitExceeded
from app.core.limiter import limiter
from app.api.api_v1.api import api_router
from app.core.config import settings
from slowapi import _rate_limit_exceeded_handler
from prometheus_fastapi_instrumentator import Instrumentator
import uuid
import time
import structlog
from app.core.logging_config import setup_logging, get_logger
from app.core.tracing import setup_tracing
from app.tasks.celery_app import celery_app
import asyncio
from app.services.kafka_service import kafka_service, ws_manager
from app.services.kafka_websocket_integration import integrate_kafka_with_websocket
from app.services.kafka_producer import kafka_producer
from app.services.kafka_admin import get_kafka_admin
from app.services.kafka_monitoring_consumer import monitoring_consumer
from app.services.kafka_email_notifier import email_notifier

# Initialize structured logging
setup_logging()
logger = get_logger("api")


# Create upload directory if it doesn't exist
# Security audit finding (2026-10-01): /docs, /redoc and the openapi.json
# schema (300+ routes, including the full admin/payments route map) were
# publicly browsable with no auth. Not a vulnerability by itself, but it
# hands an attacker the complete API surface instead of making them guess
# it. Disabled outside development; FastAPI treats None as "don't serve
# this route" for all three.
_is_prod = settings.ENVIRONMENT == "production"
app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=None if _is_prod else f"{settings.API_V1_STR}/openapi.json",
    docs_url=None if _is_prod else "/docs",
    redoc_url=None if _is_prod else "/redoc",
)

# Initialize distributed tracing
setup_tracing(app)

app.state.limiter = limiter


async def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(
        status_code=429,
        content={
            "detail": "Too many attempts. Please wait a minute and try again.",
            "error": str(exc.detail),
        },
    )


app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)

@app.middleware("http")
async def logging_middleware(request: Request, call_next):
    request_id = str(uuid.uuid4())
    structlog.contextvars.clear_contextvars()

    trace_id = None
    try:
        from opentelemetry import trace
        span = trace.get_current_span()
        trace_id = format(span.get_span_context().trace_id, "032x") if span and span.get_span_context().trace_id else None
    except (ImportError, AttributeError):
        pass

    structlog.contextvars.bind_contextvars(
        request_id=request_id,
        trace_id=trace_id,
        method=request.method,
        path=request.url.path,
        client_ip=request.client.host if request.client else "unknown",
    )
    
    start_time = time.perf_counter()
    if request.url.path == "/metrics":
        try:
            from app.modules.analytics.middleware import refresh_live_gauges_from_redis
            from app.services.external_monitoring_service import refresh_celery_queue_metrics
            refresh_live_gauges_from_redis()
            refresh_celery_queue_metrics()
        except Exception as _me:
            logger.warning("refresh_live_gauges_failed", error=str(_me))
    try:
        response = await call_next(request)
    except Exception as e:
        logger.exception("unhandled_exception", error=str(e))
        raise e
    finally:
        process_time = time.perf_counter() - start_time

    # Non-blocking Visitor Intelligence auto-capture for all public Web/Android/iOS traffic
    try:
        from app.modules.analytics.middleware import capture_http_telemetry
        capture_http_telemetry(
            request,
            response.status_code,
            response.headers.get("content-length"),
        )
    except Exception as _te:
        logger.warning("capture_http_telemetry_failed", error=str(_te))

    # Unified Prometheus traffic classification, HTTP status & security counters
    if request.url.path not in ("/metrics", "/health"):
        try:
            from app.core.metrics import (
                HTTP_TRAFFIC_CLASSIFIED_TOTAL,
                HTTP_RESPONSES_BY_CODE_TOTAL,
                SECURITY_EVENTS_TOTAL,
            )
            from app.modules.analytics.geoip import classify_traffic_source, parse_user_agent
            from app.modules.analytics.middleware import _detect_platform

            _, os_name, _, _ = parse_user_agent(request.headers.get("user-agent"))
            plat = _detect_platform(request, os_name) or "unknown"
            t_class = classify_traffic_source(request)
            route_obj = request.scope.get("route")
            endpoint_tmpl = getattr(route_obj, "path", None) or "/other"
            sc = response.status_code
            s_class = f"{sc // 100}xx"

            HTTP_TRAFFIC_CLASSIFIED_TOTAL.labels(traffic_class=t_class, platform=plat).inc()
            HTTP_RESPONSES_BY_CODE_TOTAL.labels(
                method=request.method,
                endpoint=endpoint_tmpl,
                status_code=str(sc),
                status_class=s_class,
                platform=plat,
            ).inc()
            if sc == 401:
                SECURITY_EVENTS_TOTAL.labels(event_type="auth_401", platform=plat).inc()
            elif sc == 403:
                SECURITY_EVENTS_TOTAL.labels(event_type="forbidden_403", platform=plat).inc()
            elif sc == 429:
                SECURITY_EVENTS_TOTAL.labels(event_type="rate_limited_429", platform=plat).inc()
            elif t_class == "suspicious_bot":
                SECURITY_EVENTS_TOTAL.labels(event_type="suspicious_bot", platform=plat).inc()
        except Exception:
            pass
        
    # Standard request logging
    logger.info(
        "http_request",
        status_code=response.status_code,
        latency_ms=round(process_time * 1000, 2),
    )
    
    response.headers["X-Request-ID"] = request_id

    # Security Headers
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains; preload"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=(self)"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self' https: ws: wss: data: blob: 'unsafe-inline' 'unsafe-eval'; "
        "connect-src 'self' https: ws: wss: data: blob:; "
        "frame-ancestors 'self';"
    )

    return response


from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

# GZip Compression (added first, so it executes last/innermost)
app.add_middleware(GZipMiddleware, minimum_size=1000)

# Session middleware
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.SECRET_KEY,
)

# Set all CORS enabled origins (added last, so it executes first/outermost)
cors_kwargs = {
    "allow_origins": settings.CORS_ORIGINS,
    "allow_credentials": True,
    "allow_methods": ["*"],
    "allow_headers": ["*"],
}
if not _is_prod:
    # In local development, permit local dev IP ranges and Capacitor
    cors_kwargs["allow_origin_regex"] = (
        r"(https?|capacitor)://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(1[6-9]|2[0-9]|3[01])\.\d+\.\d+)(:\d+)?"
    )
else:
    # In production, permit suqafuran domains, mobile Capacitor apps, and local dev origins
    cors_kwargs["allow_origin_regex"] = r"^(https?://([a-zA-Z0-9-]+\.)*suqafuran\.com|capacitor://(localhost|app)|https?://(localhost|127\.0\.0\.1)(:\d+)?)$"

app.add_middleware(CORSMiddleware, **cors_kwargs)

# Serve uploaded files
import os
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
app.mount("/api/v1/listings/images", StaticFiles(directory=settings.UPLOAD_DIR), name="images")

app.include_router(api_router, prefix=settings.API_V1_STR)
# Monitoring
Instrumentator().instrument(app).expose(app)


@app.on_event("startup")
async def ensure_checkout_receipt_schema():
    """
    Creates the checkout_receipt table and extends the interaction table
    (receipt_id column, listing_id made nullable) without going through
    Alembic — the migration history currently has two diverged heads, so
    a new migration isn't guaranteed to apply cleanly. This is additive
    and safe to run on every startup.
    """
    from sqlalchemy import text
    from app.db.session import engine
    from app.models.checkout_receipt import CheckoutReceipt

    try:
        CheckoutReceipt.metadata.create_all(engine, tables=[CheckoutReceipt.__table__])
        with engine.begin() as conn:
            conn.execute(text(
                "ALTER TABLE interaction ADD COLUMN IF NOT EXISTS receipt_id INTEGER "
                "REFERENCES checkout_receipt(id)"
            ))
            conn.execute(text(
                "ALTER TABLE homepage_banner ADD COLUMN IF NOT EXISTS placement VARCHAR DEFAULT 'sponsored'"
            ))
            conn.execute(text(
                "UPDATE homepage_banner SET placement = 'sponsored' WHERE placement IS NULL"
            ))
            conn.execute(text("ALTER TABLE interaction ALTER COLUMN listing_id DROP NOT NULL"))
        logger.info("checkout_receipt schema ready")
    except Exception as e:
        logger.error(f"Failed to ensure checkout_receipt schema: {e}")

    # Ensure Real-Time Visitor Intelligence & Extended Communication/Identity tables exist (idempotent)
    try:
        from app.modules.analytics.models import (
            AnalyticsCriticalAlertLog,
            AnalyticsDailySummary,
            AnalyticsEmailEvent,
            AnalyticsEvent,
            AnalyticsIdentityLink,
            AnalyticsMessageEvent,
            AnalyticsOtpEvent,
            AnalyticsReportHistory,
            AnalyticsReportSchedule,
            AnalyticsSearchLog,
            AnalyticsSession,
        )
        AnalyticsSession.metadata.create_all(
            engine,
            tables=[
                AnalyticsSession.__table__,
                AnalyticsEvent.__table__,
                AnalyticsSearchLog.__table__,
                AnalyticsDailySummary.__table__,
                AnalyticsIdentityLink.__table__,
                AnalyticsOtpEvent.__table__,
                AnalyticsEmailEvent.__table__,
                AnalyticsMessageEvent.__table__,
                AnalyticsReportSchedule.__table__,
                AnalyticsReportHistory.__table__,
                AnalyticsCriticalAlertLog.__table__,
            ],
        )
        with engine.begin() as conn:
            for ddl in (
                "ALTER TABLE analytics_session ADD COLUMN IF NOT EXISTS account_type VARCHAR(32) NOT NULL DEFAULT 'anonymous'",
                "ALTER TABLE analytics_session ADD COLUMN IF NOT EXISTS current_activity VARCHAR(64) NULL",
                "ALTER TABLE analytics_session ADD COLUMN IF NOT EXISTS searches_count INTEGER NOT NULL DEFAULT 0",
                "ALTER TABLE analytics_session ADD COLUMN IF NOT EXISTS products_viewed_count INTEGER NOT NULL DEFAULT 0",
                "ALTER TABLE visitor_analytics_event ADD COLUMN IF NOT EXISTS account_type VARCHAR(32) NULL",
                "ALTER TABLE visitor_analytics_event ADD COLUMN IF NOT EXISTS source VARCHAR(32) NOT NULL DEFAULT 'web_sdk'",
                "ALTER TABLE visitor_analytics_event ADD COLUMN IF NOT EXISTS campaign_id VARCHAR(120) NULL",
                "ALTER TABLE visitor_analytics_event ADD COLUMN IF NOT EXISTS email_event_id VARCHAR(120) NULL",
                "ALTER TABLE visitor_analytics_event ADD COLUMN IF NOT EXISTS message_id INTEGER NULL",
                "ALTER TABLE visitor_analytics_event ADD COLUMN IF NOT EXISTS conversation_id INTEGER NULL",
                "ALTER TABLE visitor_analytics_event ADD COLUMN IF NOT EXISTS sender_user_id INTEGER NULL",
                "ALTER TABLE visitor_analytics_event ADD COLUMN IF NOT EXISTS recipient_user_id INTEGER NULL",
                "ALTER TABLE visitor_analytics_event ADD COLUMN IF NOT EXISTS delivery_status VARCHAR(32) NULL",
                "ALTER TABLE conversion_funnel ADD COLUMN IF NOT EXISTS signup_at TIMESTAMP NULL",
                "ALTER TABLE conversion_funnel ADD COLUMN IF NOT EXISTS first_search_at TIMESTAMP NULL",
                "ALTER TABLE conversion_funnel ADD COLUMN IF NOT EXISTS first_view_listing_at TIMESTAMP NULL",
                "ALTER TABLE conversion_funnel ADD COLUMN IF NOT EXISTS first_add_to_cart_at TIMESTAMP NULL",
                "ALTER TABLE conversion_funnel ADD COLUMN IF NOT EXISTS first_purchase_at TIMESTAMP NULL",
                "ALTER TABLE conversion_funnel ADD COLUMN IF NOT EXISTS repeat_purchase_at TIMESTAMP NULL",
                "ALTER TABLE conversion_funnel ADD COLUMN IF NOT EXISTS current_stage VARCHAR(64) NOT NULL DEFAULT 'signup'",
                "ALTER TABLE conversion_funnel ADD COLUMN IF NOT EXISTS completed BOOLEAN NOT NULL DEFAULT FALSE",
                "ALTER TABLE conversion_funnel ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP NULL",
                'ALTER TABLE "user" ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP NULL',
                "ALTER TABLE listing ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP NULL",
                'ALTER TABLE review ADD COLUMN IF NOT EXISTS buyer_id INTEGER NULL REFERENCES "user"(id)',
                "CREATE INDEX IF NOT EXISTS ix_review_buyer_id ON review (buyer_id)",
                "ALTER TABLE review ADD COLUMN IF NOT EXISTS response VARCHAR NULL",
                "ALTER TABLE review ADD COLUMN IF NOT EXISTS responded_at TIMESTAMP NULL",
                "ALTER TABLE review ADD COLUMN IF NOT EXISTS moderation_status VARCHAR NOT NULL DEFAULT 'approved'",
                "CREATE INDEX IF NOT EXISTS ix_review_moderation_status ON review (moderation_status)",
                "ALTER TABLE review ADD COLUMN IF NOT EXISTS is_reported BOOLEAN NOT NULL DEFAULT FALSE",
                "CREATE INDEX IF NOT EXISTS ix_review_is_reported ON review (is_reported)",
                "ALTER TABLE review ADD COLUMN IF NOT EXISTS report_reason VARCHAR NULL",
                "ALTER TABLE review ADD COLUMN IF NOT EXISTS created_at TIMESTAMP NULL DEFAULT NOW()",
                "ALTER TABLE review ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP NULL DEFAULT NOW()",
            ):
                conn.execute(text(ddl))
        logger.info("visitor_intelligence extended schema ready")
    except Exception as e:
        logger.error(f"Failed to ensure visitor_intelligence schema: {e}")

    # Auto-purge users and listings whose 30-day recovery window has expired
    try:
        from sqlmodel import Session as _Session
        from app.services.retention_service import purge_expired_deleted_records
        with _Session(engine) as _db:
            res = purge_expired_deleted_records(_db)
            if res["purged_users"] or res["purged_listings"]:
                logger.info(f"Retention auto-purge: {res}")
    except Exception as e:
        logger.warning(f"Retention auto-purge skipped: {e}")


@app.on_event("startup")
async def start_background_event_consumer():
    """
    Starts the background thread that processes business/order events (stock
    alerts, CRM updates, order-status pushes, WebSocket broadcasts). Without
    this, kafka_service.send_event() calls are queued but never drained —
    notifications and realtime sockets silently never fire.

    Also integrates Kafka events with WebSocket real-time delivery.
    """
    import subprocess
    from app.db.session import SessionLocal
    ws_manager.set_event_loop(asyncio.get_event_loop())
    try:
        from app.services.realtime_broadcaster import broadcaster
        broadcaster.set_event_loop(asyncio.get_event_loop())
        await broadcaster.start_subscriber()
    except Exception as e:
        logger.debug(f"Could not start realtime broadcaster: {e}")
    try:
        from services.websocket_service import manager as chat_manager
        chat_manager.set_event_loop(asyncio.get_event_loop())
    except Exception as e:
        logger.debug(f"Could not set chat_manager loop: {e}")

    # Initialize Kafka admin and auto-create default topics with retries
    logger.info("=" * 60)
    logger.info("Initializing Kafka and creating default topics...")
    logger.info("=" * 60)

    kafka_admin = get_kafka_admin()
    # Use 'is not None' because AdminClient.__bool__() returns False even when valid
    if kafka_admin is not None and kafka_admin.admin_client is not None:
        try:
            logger.info("Calling create_default_topics...")
            success = kafka_admin.create_default_topics(retries=3, delay=2.0)
            if success:
                logger.info("Kafka topics initialized successfully")
            else:
                logger.warning("⚠️  Kafka topics initialization incomplete, attempting fallback...")
                # Try using kafka-topics CLI as fallback
                try:
                    subprocess.run([
                        "kafka-topics",
                        "--bootstrap-server", "kafka:9092",
                        "--create", "--topic", "suqafuran-orders",
                        "--partitions", "3", "--replication-factor", "1",
                        "--if-not-exists"
                    ], timeout=10, check=False)
                    logger.info("✓ Created topics via CLI fallback")
                except Exception as e:
                    logger.warning(f"⚠️  CLI fallback also failed: {e}")
        except Exception as e:
            logger.error(f"Error creating topics: {e}")
    else:
        logger.error("Kafka admin client not available")

    logger.info("=" * 60)

    # Enable Kafka + WebSocket integration
    integrate_kafka_with_websocket()

    # Start Kafka producer (for publishing domain events)
    await kafka_producer.start()

    # Start Kafka consumer
    kafka_service.start_consumer(SessionLocal)

    # Start monitoring consumer (auto-subscribes to monitoring topics)
    logger.info("=" * 60)
    logger.info("Starting Kafka Monitoring Consumer...")
    logger.info("=" * 60)
    monitoring_consumer.start()

    # Start email notifier (sends events to admin email)
    logger.info("=" * 60)
    logger.info("Starting Kafka Email Notifier...")
    logger.info("=" * 60)
    email_notifier.start()


@app.on_event("shutdown")
async def stop_kafka_services():
    """Gracefully shut down Kafka services."""
    await kafka_producer.stop()
    monitoring_consumer.stop()
    email_notifier.stop()



@app.get("/", include_in_schema=False)
def root():
    return {"message": "Welcome to Suqafuran API"}


# --- Mobile deep linking (Android App Links / iOS Universal Links) ---------
# These must be served from the domain root over HTTPS with no redirects:
#   https://app.suqafuran.com/.well-known/assetlinks.json
#   https://app.suqafuran.com/.well-known/apple-app-site-association
# `suqafuran.com` / `www.suqafuran.com` are served by the web host, so keep
# the mirrored copies in public/.well-known in sync with these values.
_ANDROID_PACKAGE = "com.suqafuran.app"
_ANDROID_SHA256 = [
    # Release keystore (android/app/suqafuran.jks). Add the Play Console
    # "App signing key certificate" SHA-256 as well when using Play App Signing.
    "9A:7E:E8:06:B9:0A:04:4D:CD:84:77:04:CB:47:BB:F7:04:2A:64:61:95:C1:6F:67:53:63:8B:A1:BA:DE:35:BB",
]
_IOS_APP_ID = "2969422VU2.com.suqafuran.app"

_ASSET_LINKS = [
    {
        "relation": ["delegate_permission/common.handle_all_urls"],
        "target": {
            "namespace": "android_app",
            "package_name": _ANDROID_PACKAGE,
            "sha256_cert_fingerprints": _ANDROID_SHA256,
        },
    }
]

_APPLE_APP_SITE_ASSOCIATION = {
    "applinks": {
        "details": [
            {
                "appID": _IOS_APP_ID,
                "components": [
                    {"/": "/listing/*", "comment": "Listing detail"},
                    {"/": "/shop/*", "comment": "Shop detail"},
                    {"/": "/seller/*", "comment": "Seller shop"},
                    {"/": "/category/*", "comment": "Category browse"},
                    {"/": "/search*", "comment": "Search"},
                    {"/": "/login*", "comment": "Login"},
                    {"/": "/signup*", "comment": "Registration"},
                    {"/": "/register*", "comment": "Registration alias"},
                    {"/": "/reset-password*", "comment": "Password reset"},
                    {"/": "/messages*", "comment": "Messages"},
                    {"/": "/orders*", "comment": "Orders"},
                    {"/": "/*", "comment": "All other app routes"},
                ],
            }
        ]
    }
}


@app.get("/.well-known/assetlinks.json", include_in_schema=False)
def android_asset_links():
    return JSONResponse(content=_ASSET_LINKS)


@app.get("/.well-known/apple-app-site-association", include_in_schema=False)
def apple_app_site_association():
    # Must be application/json (not text/plain) for iOS to accept it.
    return JSONResponse(content=_APPLE_APP_SITE_ASSOCIATION)



@app.get("/health", include_in_schema=False)
def health():
    """Health probe used by Docker, load balancers, and uptime monitors."""
    checks = {"status": "ok", "db": "ok", "redis": "ok"}
    status_code = 200

    # DB check
    try:
        from app.db.session import engine
        from sqlalchemy import text
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as e:
        checks["db"] = f"error: {e}"
        checks["status"] = "degraded"
        status_code = 503

    # Redis check
    try:
        from app.services.cache_service import cache
        cache.client.ping()
    except Exception as e:
        checks["redis"] = f"error: {e}"
        checks["status"] = "degraded"
        status_code = 503

    return JSONResponse(content=checks, status_code=status_code)

