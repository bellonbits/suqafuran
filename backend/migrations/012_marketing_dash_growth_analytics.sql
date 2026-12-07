-- Migration 012: Marketing Dash — Attribution, Campaign Spend, Deactivation & Audit Extensions
-- Idempotent for PostgreSQL; complements 009/010/011 analytics tables.

ALTER TABLE analytics_session ADD COLUMN IF NOT EXISTS utm_content VARCHAR(120);
ALTER TABLE analytics_session ADD COLUMN IF NOT EXISTS utm_term VARCHAR(120);
ALTER TABLE analytics_session ADD COLUMN IF NOT EXISTS campaign_id VARCHAR(120);
ALTER TABLE analytics_session ADD COLUMN IF NOT EXISTS first_touch_source VARCHAR(100);
ALTER TABLE analytics_session ADD COLUMN IF NOT EXISTS first_touch_medium VARCHAR(100);
ALTER TABLE analytics_session ADD COLUMN IF NOT EXISTS first_touch_campaign VARCHAR(120);
ALTER TABLE analytics_session ADD COLUMN IF NOT EXISTS last_touch_source VARCHAR(100);
ALTER TABLE analytics_session ADD COLUMN IF NOT EXISTS last_touch_medium VARCHAR(100);
ALTER TABLE analytics_session ADD COLUMN IF NOT EXISTS last_touch_campaign VARCHAR(120);
ALTER TABLE analytics_session ADD COLUMN IF NOT EXISTS is_bot BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE analytics_session ADD COLUMN IF NOT EXISTS is_suspicious BOOLEAN NOT NULL DEFAULT FALSE;

CREATE INDEX IF NOT EXISTS ix_analytics_session_campaign_id ON analytics_session (campaign_id);
CREATE INDEX IF NOT EXISTS ix_analytics_session_is_bot ON analytics_session (is_bot);

CREATE TABLE IF NOT EXISTS analytics_marketing_campaign (
    campaign_id VARCHAR(120) PRIMARY KEY,
    name VARCHAR(200) NOT NULL,
    objective VARCHAR(120),
    owner_name VARCHAR(120),
    channel VARCHAR(48) NOT NULL DEFAULT 'paid_social',
    start_date DATE,
    end_date DATE,
    budget DOUBLE PRECISION,
    currency VARCHAR(8) NOT NULL DEFAULT 'KES',
    target_audience VARCHAR(200),
    target_registrations INTEGER,
    target_activated_sellers INTEGER,
    status VARCHAR(24) NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_mkt_campaign_channel_status ON analytics_marketing_campaign (channel, status);
CREATE INDEX IF NOT EXISTS ix_mkt_campaign_dates ON analytics_marketing_campaign (start_date, end_date);

CREATE TABLE IF NOT EXISTS analytics_campaign_spend (
    id VARCHAR(64) PRIMARY KEY,
    campaign_id VARCHAR(120) NOT NULL REFERENCES analytics_marketing_campaign(campaign_id) ON DELETE CASCADE,
    spend_date DATE NOT NULL,
    amount DOUBLE PRECISION NOT NULL DEFAULT 0,
    currency VARCHAR(8) NOT NULL DEFAULT 'KES',
    source_type VARCHAR(32) NOT NULL DEFAULT 'manual_import',
    notes VARCHAR(300),
    imported_by_user_id INTEGER REFERENCES "user"(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_mkt_spend_campaign_date ON analytics_campaign_spend (campaign_id, spend_date);

CREATE TABLE IF NOT EXISTS analytics_attribution_touch (
    id VARCHAR(64) PRIMARY KEY,
    anonymous_id VARCHAR(64) NOT NULL,
    session_id VARCHAR(64) NOT NULL,
    user_id INTEGER REFERENCES "user"(id) ON DELETE SET NULL,
    touch_type VARCHAR(16) NOT NULL DEFAULT 'first',
    channel VARCHAR(32) NOT NULL DEFAULT 'direct',
    utm_source VARCHAR(100),
    utm_medium VARCHAR(100),
    utm_campaign VARCHAR(120),
    utm_content VARCHAR(120),
    utm_term VARCHAR(120),
    campaign_id VARCHAR(120),
    landing_page VARCHAR(500),
    referrer_host VARCHAR(160),
    country VARCHAR(64),
    city VARCHAR(64),
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_attr_touch_anon_type ON analytics_attribution_touch (anonymous_id, touch_type);
CREATE INDEX IF NOT EXISTS ix_attr_touch_user_type ON analytics_attribution_touch (user_id, touch_type);
CREATE INDEX IF NOT EXISTS ix_attr_touch_campaign_time ON analytics_attribution_touch (campaign_id, occurred_at);

CREATE TABLE IF NOT EXISTS analytics_account_deactivation (
    id VARCHAR(64) PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES "user"(id) ON DELETE CASCADE,
    account_type VARCHAR(32) NOT NULL DEFAULT 'buyer',
    reason VARCHAR(300),
    source VARCHAR(32) NOT NULL DEFAULT 'self_service',
    deactivated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_acct_deact_user_time ON analytics_account_deactivation (user_id, deactivated_at);

CREATE TABLE IF NOT EXISTS analytics_audit_log (
    id VARCHAR(64) PRIMARY KEY,
    admin_user_id INTEGER NOT NULL REFERENCES "user"(id) ON DELETE CASCADE,
    action VARCHAR(64) NOT NULL,
    resource VARCHAR(120) NOT NULL,
    target_id VARCHAR(120),
    ip_address VARCHAR(64),
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_vi_audit_admin_time ON analytics_audit_log (admin_user_id, occurred_at);
CREATE INDEX IF NOT EXISTS ix_vi_audit_resource ON analytics_audit_log (resource, occurred_at);
