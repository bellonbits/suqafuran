-- Migration 010: Extended Customer Identity, OTP/Password Reset, Email Intelligence,
-- Messaging Metadata & City-Level Geographic Intelligence
-- Additive & idempotent DDL safe for DigitalOcean Managed PostgreSQL 15+

-- 1. Extend analytics_session with account_type, current_activity, and engagement counters
ALTER TABLE analytics_session ADD COLUMN IF NOT EXISTS account_type VARCHAR(32) NOT NULL DEFAULT 'anonymous';
ALTER TABLE analytics_session ADD COLUMN IF NOT EXISTS current_activity VARCHAR(64) NULL;
ALTER TABLE analytics_session ADD COLUMN IF NOT EXISTS searches_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE analytics_session ADD COLUMN IF NOT EXISTS products_viewed_count INTEGER NOT NULL DEFAULT 0;

CREATE INDEX IF NOT EXISTS ix_analytics_session_account_type ON analytics_session (account_type, last_seen_at);
CREATE INDEX IF NOT EXISTS ix_analytics_session_city_time ON analytics_session (city, started_at);

-- 2. Extend visitor_analytics_event with extended schema references (zero duplicated PII)
ALTER TABLE visitor_analytics_event ADD COLUMN IF NOT EXISTS account_type VARCHAR(32) NULL;
ALTER TABLE visitor_analytics_event ADD COLUMN IF NOT EXISTS source VARCHAR(32) NOT NULL DEFAULT 'web_sdk';
ALTER TABLE visitor_analytics_event ADD COLUMN IF NOT EXISTS campaign_id VARCHAR(120) NULL;
ALTER TABLE visitor_analytics_event ADD COLUMN IF NOT EXISTS email_event_id VARCHAR(120) NULL;
ALTER TABLE visitor_analytics_event ADD COLUMN IF NOT EXISTS message_id INTEGER NULL;
ALTER TABLE visitor_analytics_event ADD COLUMN IF NOT EXISTS conversation_id INTEGER NULL;
ALTER TABLE visitor_analytics_event ADD COLUMN IF NOT EXISTS sender_user_id INTEGER NULL;
ALTER TABLE visitor_analytics_event ADD COLUMN IF NOT EXISTS recipient_user_id INTEGER NULL;
ALTER TABLE visitor_analytics_event ADD COLUMN IF NOT EXISTS delivery_status VARCHAR(32) NULL;

CREATE INDEX IF NOT EXISTS ix_vi_event_campaign_time ON visitor_analytics_event (campaign_id, occurred_at);
CREATE INDEX IF NOT EXISTS ix_vi_event_conversation_time ON visitor_analytics_event (conversation_id, occurred_at);
CREATE INDEX IF NOT EXISTS ix_vi_event_city_time ON visitor_analytics_event (city, occurred_at);

-- 3. Consented anonymous-to-authenticated identity link ledger
CREATE TABLE IF NOT EXISTS analytics_identity_link (
    id VARCHAR(64) PRIMARY KEY,
    anonymous_id VARCHAR(64) NOT NULL,
    session_id VARCHAR(64) NOT NULL,
    user_id INTEGER NOT NULL REFERENCES "user"(id) ON DELETE CASCADE,
    link_reason VARCHAR(32) NOT NULL DEFAULT 'login',
    linked_events_count INTEGER NOT NULL DEFAULT 0,
    linked_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_vi_identity_link_user ON analytics_identity_link (user_id, linked_at);
CREATE INDEX IF NOT EXISTS ix_vi_identity_link_anon ON analytics_identity_link (anonymous_id, session_id);

-- 4. Dedicated OTP & Password Reset Monitoring table (STRICTLY ZERO OTP VALUES OR RESET TOKENS)
CREATE TABLE IF NOT EXISTS analytics_otp_event (
    id VARCHAR(64) PRIMARY KEY,
    event_id VARCHAR(64) NOT NULL UNIQUE,
    event_name VARCHAR(64) NOT NULL,
    purpose VARCHAR(32) NOT NULL DEFAULT 'registration',
    channel VARCHAR(16) NOT NULL DEFAULT 'email',
    provider VARCHAR(32) NOT NULL DEFAULT 'unknown',
    identifier_hash VARCHAR(64) NOT NULL,
    user_id INTEGER NULL REFERENCES "user"(id) ON DELETE SET NULL,
    session_id VARCHAR(64) NULL,
    platform VARCHAR(16) NOT NULL DEFAULT 'web',
    country VARCHAR(64) NOT NULL DEFAULT 'Unknown',
    region VARCHAR(64) NULL,
    city VARCHAR(64) NOT NULL DEFAULT 'Unknown City',
    delivery_status VARCHAR(32) NOT NULL DEFAULT 'requested',
    provider_message_id VARCHAR(128) NULL,
    failure_category VARCHAR(64) NULL,
    latency_seconds DOUBLE PRECISION NULL,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    is_test BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE INDEX IF NOT EXISTS ix_otp_event_name_time ON analytics_otp_event (event_name, occurred_at);
CREATE INDEX IF NOT EXISTS ix_otp_event_purpose_time ON analytics_otp_event (purpose, occurred_at);
CREATE INDEX IF NOT EXISTS ix_otp_event_provider_time ON analytics_otp_event (provider, occurred_at);
CREATE INDEX IF NOT EXISTS ix_otp_event_geo_time ON analytics_otp_event (country, city, occurred_at);
CREATE INDEX IF NOT EXISTS ix_otp_event_ident_time ON analytics_otp_event (identifier_hash, occurred_at);
CREATE INDEX IF NOT EXISTS ix_otp_event_provider_msg ON analytics_otp_event (provider_message_id);

-- 5. Dedicated Email Communication & Marketing Campaign Intelligence table
CREATE TABLE IF NOT EXISTS analytics_email_event (
    id VARCHAR(64) PRIMARY KEY,
    event_id VARCHAR(128) NOT NULL UNIQUE,
    provider_message_id VARCHAR(128) NULL,
    tracking_token VARCHAR(128) NULL,
    email_scope VARCHAR(24) NOT NULL DEFAULT 'transactional',
    email_category VARCHAR(48) NOT NULL DEFAULT 'system_notification',
    campaign_id VARCHAR(120) NULL,
    campaign_name VARCHAR(160) NULL,
    email_subject VARCHAR(240) NULL,
    provider VARCHAR(32) NOT NULL DEFAULT 'resend',
    user_id INTEGER NULL REFERENCES "user"(id) ON DELETE SET NULL,
    recipient_hash VARCHAR(64) NULL,
    event_type VARCHAR(32) NOT NULL,
    is_automated_scanner BOOLEAN NOT NULL DEFAULT FALSE,
    link_url VARCHAR(300) NULL,
    country VARCHAR(64) NOT NULL DEFAULT 'Unknown',
    city VARCHAR(64) NOT NULL DEFAULT 'Unknown City',
    failure_reason VARCHAR(200) NULL,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    is_test BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE INDEX IF NOT EXISTS ix_email_event_type_time ON analytics_email_event (event_type, occurred_at);
CREATE INDEX IF NOT EXISTS ix_email_event_scope_cat ON analytics_email_event (email_scope, email_category, occurred_at);
CREATE INDEX IF NOT EXISTS ix_email_event_campaign_time ON analytics_email_event (campaign_id, occurred_at);
CREATE INDEX IF NOT EXISTS ix_email_event_user_time ON analytics_email_event (user_id, occurred_at);
CREATE INDEX IF NOT EXISTS ix_email_event_provider_msg ON analytics_email_event (provider_message_id);
CREATE INDEX IF NOT EXISTS ix_email_event_token ON analytics_email_event (tracking_token);

-- 6. Dedicated Messaging Activity Metadata table (STRICTLY ZERO MESSAGE BODY OR ATTACHMENT CONTENT)
CREATE TABLE IF NOT EXISTS analytics_message_event (
    id VARCHAR(64) PRIMARY KEY,
    event_id VARCHAR(64) NOT NULL UNIQUE,
    event_name VARCHAR(32) NOT NULL,
    message_id INTEGER NULL,
    conversation_id INTEGER NULL,
    listing_id INTEGER NULL,
    sender_user_id INTEGER NOT NULL REFERENCES "user"(id) ON DELETE CASCADE,
    recipient_user_id INTEGER NOT NULL REFERENCES "user"(id) ON DELETE CASCADE,
    sender_account_type VARCHAR(24) NOT NULL DEFAULT 'buyer',
    recipient_account_type VARCHAR(24) NOT NULL DEFAULT 'seller',
    delivery_status VARCHAR(24) NOT NULL DEFAULT 'sent',
    has_attachment BOOLEAN NOT NULL DEFAULT FALSE,
    platform VARCHAR(16) NOT NULL DEFAULT 'web',
    sender_country VARCHAR(64) NOT NULL DEFAULT 'Unknown',
    sender_city VARCHAR(64) NOT NULL DEFAULT 'Unknown City',
    recipient_country VARCHAR(64) NULL,
    recipient_city VARCHAR(64) NULL,
    conversation_created_at TIMESTAMPTZ NULL,
    read_at TIMESTAMPTZ NULL,
    response_time_seconds DOUBLE PRECISION NULL,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    is_test BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE INDEX IF NOT EXISTS ix_msg_event_name_time ON analytics_message_event (event_name, occurred_at);
CREATE INDEX IF NOT EXISTS ix_msg_event_conv_time ON analytics_message_event (conversation_id, occurred_at);
CREATE INDEX IF NOT EXISTS ix_msg_event_sender_time ON analytics_message_event (sender_user_id, occurred_at);
CREATE INDEX IF NOT EXISTS ix_msg_event_recipient_time ON analytics_message_event (recipient_user_id, occurred_at);
CREATE INDEX IF NOT EXISTS ix_msg_event_geo_time ON analytics_message_event (sender_country, sender_city, occurred_at);
