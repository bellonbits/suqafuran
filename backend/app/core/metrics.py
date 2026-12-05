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
