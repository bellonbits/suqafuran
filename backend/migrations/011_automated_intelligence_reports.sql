-- 011_automated_intelligence_reports.sql
-- Suqafuran Automated Scheduled Intelligence Reports (EAT) & Critical Alert Notifications
-- Idempotent PostgreSQL DDL. Never stores OTP values, passwords, reset tokens, or private message content.

CREATE TABLE IF NOT EXISTS analytics_report_schedule (
    report_type VARCHAR(24) PRIMARY KEY,
    title VARCHAR(160) NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    schedule_hour_eat INTEGER NOT NULL DEFAULT 7,
    schedule_minute_eat INTEGER NOT NULL DEFAULT 0,
    timezone_name VARCHAR(64) NOT NULL DEFAULT 'Africa/Nairobi',
    recipients JSONB NOT NULL DEFAULT '["petergatitu61@gmail.com"]'::jsonb,
    cc_recipients JSONB NOT NULL DEFAULT '[]'::jsonb,
    include_registered_names BOOLEAN NOT NULL DEFAULT TRUE,
    grafana_base_url VARCHAR(255) NOT NULL DEFAULT 'https://monitor.suqafuran.com',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS analytics_report_history (
    id VARCHAR(64) PRIMARY KEY,
    dedup_key VARCHAR(120) NOT NULL UNIQUE,
    report_type VARCHAR(24) NOT NULL,
    trigger_source VARCHAR(24) NOT NULL DEFAULT 'scheduled',
    report_date_eat VARCHAR(16) NOT NULL,
    timezone_name VARCHAR(64) NOT NULL DEFAULT 'Africa/Nairobi',
    period_start_utc TIMESTAMPTZ NOT NULL,
    period_end_utc TIMESTAMPTZ NOT NULL,
    is_partial_period BOOLEAN NOT NULL DEFAULT FALSE,
    subject VARCHAR(240) NOT NULL,
    recipients JSONB NOT NULL DEFAULT '[]'::jsonb,
    cc_recipients JSONB NOT NULL DEFAULT '[]'::jsonb,
    status VARCHAR(32) NOT NULL DEFAULT 'generating',
    provider_used VARCHAR(32) NULL,
    provider_message_id VARCHAR(128) NULL,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    error_message TEXT NULL,
    metrics_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    generated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    dispatched_at TIMESTAMPTZ NULL
);

CREATE INDEX IF NOT EXISTS ix_report_history_type_gen ON analytics_report_history (report_type, generated_at DESC);
CREATE INDEX IF NOT EXISTS ix_report_history_status_gen ON analytics_report_history (status, generated_at DESC);
CREATE INDEX IF NOT EXISTS ix_report_history_date_eat ON analytics_report_history (report_date_eat, report_type);

CREATE TABLE IF NOT EXISTS analytics_critical_alert_log (
    id VARCHAR(64) PRIMARY KEY,
    alert_key VARCHAR(160) NOT NULL,
    alert_type VARCHAR(48) NOT NULL,
    severity VARCHAR(16) NOT NULL DEFAULT 'critical',
    title VARCHAR(200) NOT NULL,
    summary TEXT NOT NULL,
    metric_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    recipients JSONB NOT NULL DEFAULT '[]'::jsonb,
    cc_recipients JSONB NOT NULL DEFAULT '[]'::jsonb,
    status VARCHAR(32) NOT NULL DEFAULT 'pending',
    provider_used VARCHAR(32) NULL,
    provider_message_id VARCHAR(128) NULL,
    error_message TEXT NULL,
    triggered_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    dispatched_at TIMESTAMPTZ NULL
);

CREATE INDEX IF NOT EXISTS ix_crit_alert_key_time ON analytics_critical_alert_log (alert_key, triggered_at DESC);
CREATE INDEX IF NOT EXISTS ix_crit_alert_type_time ON analytics_critical_alert_log (alert_type, triggered_at DESC);
CREATE INDEX IF NOT EXISTS ix_crit_alert_status_time ON analytics_critical_alert_log (status, triggered_at DESC);

-- Seed default EAT schedules (07:00 Morning, 12:00 Midday, 17:00 Evening) idempotently
INSERT INTO analytics_report_schedule (
    report_type, title, enabled, schedule_hour_eat, schedule_minute_eat,
    timezone_name, recipients, cc_recipients, include_registered_names, grafana_base_url
)
VALUES
    (
        'morning',
        'Morning Intelligence Report',
        TRUE, 7, 0, 'Africa/Nairobi',
        '["petergatitu61@gmail.com"]'::jsonb, '[]'::jsonb, TRUE, 'https://monitor.suqafuran.com'
    ),
    (
        'midday',
        'Midday Intelligence Report',
        TRUE, 12, 0, 'Africa/Nairobi',
        '["petergatitu61@gmail.com"]'::jsonb, '[]'::jsonb, TRUE, 'https://monitor.suqafuran.com'
    ),
    (
        'evening',
        'Evening Intelligence Report',
        TRUE, 17, 0, 'Africa/Nairobi',
        '["petergatitu61@gmail.com"]'::jsonb, '[]'::jsonb, TRUE, 'https://monitor.suqafuran.com'
    )
ON CONFLICT (report_type) DO NOTHING;
