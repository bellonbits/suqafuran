from prometheus_client import Counter, Histogram, Gauge

# Business Metrics
LISTINGS_CREATED_TOTAL = Counter(
    "suqafuran_listings_created_total", 
    "Total number of listings created", 
    ["category", "location"]
)

USER_REGISTRATIONS_TOTAL = Counter(
    "suqafuran_user_registrations_total", 
    "Total number of new user registrations",
    ["method"] # e.g., email, google, github
)

SUCCESSFUL_LOGINS_TOTAL = Counter(
    "suqafuran_successful_logins_total", 
    "Total number of successful user logins"
)

# AI Service Metrics
AI_PROCESSING_TIME = Histogram(
    "suqafuran_ai_processing_seconds", 
    "Time spent processing listings with AI",
    ["task_type"] # e.g., translation, tagging, fraud_check
)

AI_FAILURE_TOTAL = Counter(
    "suqafuran_ai_failure_total", 
    "Total number of AI processing failures",
    ["task_type", "error_code"]
)

# Payment Metrics
TRANSACTIONS_TOTAL = Counter(
    "suqafuran_transactions_total", 
    "Total number of transaction attempts",
    ["status", "provider"] # e.g., success/failed, mpesa/card
)

# Queue Metrics (tracked via app instrumentation)
ACTIVE_WEBSOCKET_CONNECTIONS = Gauge(
    "suqafuran_active_websocket_connections",
    "Number of currently active websocket connections"
)

# Real-Time Visitor Intelligence Metrics
ACTIVE_VISITORS_GAUGE = Gauge(
    "suqafuran_active_visitors",
    "Currently active unique visitors within the configured inactivity window",
    ["platform"]
)

ACTIVE_SESSIONS_GAUGE = Gauge(
    "suqafuran_active_sessions",
    "Currently active visitor sessions within the configured inactivity window"
)

ACTIVE_REGISTERED_VISITORS_GAUGE = Gauge(
    "suqafuran_active_registered_visitors",
    "Currently active logged-in registered members within the configured inactivity window"
)

ACTIVE_ANONYMOUS_VISITORS_GAUGE = Gauge(
    "suqafuran_active_anonymous_visitors",
    "Currently active anonymous guest visitors within the configured inactivity window"
)

ANALYTICS_EVENTS_TOTAL = Counter(
    "suqafuran_analytics_events_total",
    "Total validated visitor intelligence events ingested",
    ["event_name", "platform"]
)

SEARCH_QUERIES_TOTAL = Counter(
    "suqafuran_search_queries_total",
    "Total marketplace searches recorded",
    ["platform", "has_results"]
)

ZERO_RESULT_SEARCHES_TOTAL = Counter(
    "suqafuran_zero_result_searches_total",
    "Total zero-result marketplace searches (inventory gap indicator)",
    ["platform"]
)

REGISTRATION_FUNNEL_TOTAL = Counter(
    "suqafuran_registration_funnel_total",
    "Registration journey stage transitions",
    ["stage", "platform"]
)

VERIFICATION_EVENTS_TOTAL = Counter(
    "suqafuran_verification_events_total",
    "Verification journey outcomes (started, delivered, completed, failed)",
    ["outcome", "platform"]
)

FRONTEND_ERRORS_TOTAL = Counter(
    "suqafuran_frontend_errors_total",
    "Client-side web/Android/iOS runtime errors reported by analytics SDK",
    ["platform", "error_type"]
)

CELERY_TASK_FAILURES_TOTAL = Counter(
    "suqafuran_celery_task_failures_total",
    "Total failed Celery background tasks",
    ["task_name"]
)

# Extended OTP, Password Reset, Email & Messaging Intelligence Metrics
OTP_EVENTS_TOTAL = Counter(
    "suqafuran_otp_events_total",
    "OTP and verification lifecycle events (metadata only, zero OTP values)",
    ["event_name", "purpose", "channel", "provider", "platform"]
)

PASSWORD_RESET_EVENTS_TOTAL = Counter(
    "suqafuran_password_reset_events_total",
    "Password reset lifecycle events (zero tokens or passwords)",
    ["event_name", "platform"]
)

EMAIL_EVENTS_TOTAL = Counter(
    "suqafuran_email_events_total",
    "Transactional and marketing email delivery and engagement events",
    ["email_scope", "email_category", "event_type", "provider"]
)

MESSAGING_EVENTS_TOTAL = Counter(
    "suqafuran_messaging_events_total",
    "Marketplace messaging metadata events (zero message contents)",
    ["event_name", "platform"]
)

# Unified Traffic Classification, HTTP Status & Security Metrics (low-cardinality labels only)
HTTP_TRAFFIC_CLASSIFIED_TOTAL = Counter(
    "suqafuran_http_traffic_classified_total",
    "HTTP requests classified into human, crawler, monitor, suspicious_bot, or unknown",
    ["traffic_class", "platform"]
)

HTTP_RESPONSES_BY_CODE_TOTAL = Counter(
    "suqafuran_http_responses_by_code_total",
    "HTTP responses broken down by method, route template, status code, status class, and platform",
    ["method", "endpoint", "status_code", "status_class", "platform"]
)

SECURITY_EVENTS_TOTAL = Counter(
    "suqafuran_security_events_total",
    "Security and abuse signals (401/403/429/turnstile/bot_block)",
    ["event_type", "platform"]
)

# Mobile App Telemetry (Android & iOS — no device IDs or PII)
MOBILE_TELEMETRY_TOTAL = Counter(
    "suqafuran_mobile_telemetry_total",
    "Mobile application lifecycle, crash, network, and auth events by platform and app version",
    ["platform", "app_version", "event_type", "os_name"]
)

MOBILE_STARTUP_SECONDS = Histogram(
    "suqafuran_mobile_startup_seconds",
    "Mobile app cold/warm startup duration in seconds",
    ["platform", "app_version"],
    buckets=(0.25, 0.5, 1.0, 1.5, 2.0, 3.0, 5.0, 10.0)
)

# Business Activity Events (distinct from raw HTTP requests)
BUSINESS_EVENTS_TOTAL = Counter(
    "suqafuran_business_events_total",
    "Verified marketplace business activity events",
    ["event_type", "outcome"]
)

# Celery Queue Depth & Task Runs
CELERY_QUEUE_SIZE = Gauge(
    "suqafuran_celery_queue_size",
    "Current Redis-backed Celery queue length",
    ["queue"]
)

CELERY_TASK_RUNS_TOTAL = Counter(
    "suqafuran_celery_task_runs_total",
    "Total Celery task executions by status",
    ["task_name", "status"]
)

# External Integrations: Cloudflare & Google Analytics 4 (populated when credentials are configured)
CLOUDFLARE_REQUESTS_TOTAL = Gauge(
    "suqafuran_cloudflare_requests_total",
    "Cloudflare zone HTTP requests over the last 24h window",
    ["cache_status"]
)

CLOUDFLARE_THREATS_TOTAL = Gauge(
    "suqafuran_cloudflare_threats_total",
    "Cloudflare security threats / WAF blocked requests over the last 24h window"
)

CLOUDFLARE_BANDWIDTH_BYTES = Gauge(
    "suqafuran_cloudflare_bandwidth_bytes",
    "Cloudflare zone bandwidth bytes over the last 24h window"
)

GA4_METRICS_GAUGE = Gauge(
    "suqafuran_ga4_metrics",
    "Google Analytics 4 website metrics over the last 24h window",
    ["metric"]
)
