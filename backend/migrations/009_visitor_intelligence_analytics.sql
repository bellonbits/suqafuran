-- Migration 009: Suqafuran Real-Time Visitor Intelligence & Grafana Analytics Tables
-- Idempotent DDL safe to execute on PostgreSQL 15+ (DigitalOcean Managed PostgreSQL)

CREATE TABLE IF NOT EXISTS analytics_session (
    session_id VARCHAR(64) PRIMARY KEY,
    anonymous_id VARCHAR(64) NOT NULL,
    user_id INTEGER NULL REFERENCES "user"(id) ON DELETE SET NULL,
    is_returning BOOLEAN NOT NULL DEFAULT FALSE,
    is_registered BOOLEAN NOT NULL DEFAULT FALSE,
    platform VARCHAR(16) NOT NULL DEFAULT 'web',
    device_type VARCHAR(16) NOT NULL DEFAULT 'desktop',
    os_name VARCHAR(48) NOT NULL DEFAULT 'Unknown',
    browser_name VARCHAR(48) NOT NULL DEFAULT 'Unknown',
    app_version VARCHAR(32) NULL,
    country VARCHAR(64) NOT NULL DEFAULT 'Unknown',
    country_code VARCHAR(8) NULL,
    region VARCHAR(64) NULL,
    city VARCHAR(64) NULL,
    latitude DOUBLE PRECISION NULL,
    longitude DOUBLE PRECISION NULL,
    traffic_channel VARCHAR(32) NOT NULL DEFAULT 'direct',
    utm_source VARCHAR(100) NULL,
    utm_medium VARCHAR(100) NULL,
    utm_campaign VARCHAR(120) NULL,
    referrer_host VARCHAR(160) NULL,
    landing_page VARCHAR(500) NULL,
    last_page VARCHAR(500) NULL,
    page_views INTEGER NOT NULL DEFAULT 0,
    event_count INTEGER NOT NULL DEFAULT 0,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ended_at TIMESTAMPTZ NULL,
    duration_seconds INTEGER NOT NULL DEFAULT 0,
    is_test BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE INDEX IF NOT EXISTS ix_analytics_session_anonymous_id ON analytics_session (anonymous_id);
CREATE INDEX IF NOT EXISTS ix_analytics_session_user_id ON analytics_session (user_id);
CREATE INDEX IF NOT EXISTS ix_analytics_session_started_at ON analytics_session (started_at);
CREATE INDEX IF NOT EXISTS ix_analytics_session_last_seen ON analytics_session (last_seen_at);
CREATE INDEX IF NOT EXISTS ix_analytics_session_started_platform ON analytics_session (started_at, platform);
CREATE INDEX IF NOT EXISTS ix_analytics_session_country_city ON analytics_session (country, city);
CREATE INDEX IF NOT EXISTS ix_analytics_session_channel ON analytics_session (traffic_channel, started_at);

CREATE TABLE IF NOT EXISTS visitor_analytics_event (
    event_id VARCHAR(64) PRIMARY KEY,
    event_name VARCHAR(64) NOT NULL,
    session_id VARCHAR(64) NOT NULL,
    anonymous_id VARCHAR(64) NOT NULL,
    user_id INTEGER NULL REFERENCES "user"(id) ON DELETE SET NULL,
    platform VARCHAR(16) NOT NULL DEFAULT 'web',
    device_type VARCHAR(16) NOT NULL DEFAULT 'desktop',
    os_name VARCHAR(48) NOT NULL DEFAULT 'Unknown',
    browser_name VARCHAR(48) NOT NULL DEFAULT 'Unknown',
    app_version VARCHAR(32) NULL,
    page_url VARCHAR(500) NULL,
    screen_name VARCHAR(128) NULL,
    country VARCHAR(64) NOT NULL DEFAULT 'Unknown',
    country_code VARCHAR(8) NULL,
    region VARCHAR(64) NULL,
    city VARCHAR(64) NULL,
    latitude DOUBLE PRECISION NULL,
    longitude DOUBLE PRECISION NULL,
    traffic_channel VARCHAR(32) NOT NULL DEFAULT 'direct',
    utm_source VARCHAR(100) NULL,
    utm_medium VARCHAR(100) NULL,
    utm_campaign VARCHAR(120) NULL,
    listing_id INTEGER NULL,
    category_name VARCHAR(100) NULL,
    shop_id INTEGER NULL,
    event_properties JSONB NOT NULL DEFAULT '{}'::jsonb,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    is_test BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE INDEX IF NOT EXISTS ix_vi_event_name_time ON visitor_analytics_event (event_name, occurred_at);
CREATE INDEX IF NOT EXISTS ix_vi_event_session_time ON visitor_analytics_event (session_id, occurred_at);
CREATE INDEX IF NOT EXISTS ix_vi_event_platform_time ON visitor_analytics_event (platform, occurred_at);
CREATE INDEX IF NOT EXISTS ix_vi_event_country_time ON visitor_analytics_event (country, occurred_at);
CREATE INDEX IF NOT EXISTS ix_vi_event_listing_time ON visitor_analytics_event (listing_id, occurred_at);
CREATE INDEX IF NOT EXISTS ix_vi_event_category ON visitor_analytics_event (category_name);
CREATE INDEX IF NOT EXISTS ix_vi_event_shop ON visitor_analytics_event (shop_id);

CREATE TABLE IF NOT EXISTS analytics_search_log (
    id VARCHAR(64) PRIMARY KEY,
    event_id VARCHAR(64) NOT NULL UNIQUE,
    session_id VARCHAR(64) NOT NULL,
    anonymous_id VARCHAR(64) NOT NULL,
    user_id INTEGER NULL REFERENCES "user"(id) ON DELETE SET NULL,
    platform VARCHAR(16) NOT NULL DEFAULT 'web',
    query_raw VARCHAR(200) NOT NULL,
    query_normalized VARCHAR(200) NOT NULL,
    selected_category VARCHAR(100) NULL,
    results_count INTEGER NOT NULL DEFAULT 0,
    is_zero_result BOOLEAN NOT NULL DEFAULT FALSE,
    is_low_result BOOLEAN NOT NULL DEFAULT FALSE,
    clicked_result BOOLEAN NOT NULL DEFAULT FALSE,
    opened_product BOOLEAN NOT NULL DEFAULT FALSE,
    contacted_seller BOOLEAN NOT NULL DEFAULT FALSE,
    country VARCHAR(64) NOT NULL DEFAULT 'Unknown',
    city VARCHAR(64) NULL,
    searched_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    is_test BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE INDEX IF NOT EXISTS ix_analytics_search_query_time ON analytics_search_log (query_normalized, searched_at);
CREATE INDEX IF NOT EXISTS ix_analytics_search_zero_time ON analytics_search_log (is_zero_result, searched_at);
CREATE INDEX IF NOT EXISTS ix_analytics_search_geo_time ON analytics_search_log (country, city, searched_at);
CREATE INDEX IF NOT EXISTS ix_analytics_search_session_time ON analytics_search_log (session_id, searched_at);

CREATE TABLE IF NOT EXISTS analytics_daily_summary (
    id VARCHAR(64) PRIMARY KEY,
    metric_date DATE NOT NULL,
    platform VARCHAR(16) NOT NULL DEFAULT 'web',
    country VARCHAR(64) NOT NULL DEFAULT 'Unknown',
    traffic_channel VARCHAR(32) NOT NULL DEFAULT 'direct',
    total_sessions INTEGER NOT NULL DEFAULT 0,
    unique_visitors INTEGER NOT NULL DEFAULT 0,
    new_visitors INTEGER NOT NULL DEFAULT 0,
    returning_visitors INTEGER NOT NULL DEFAULT 0,
    registered_sessions INTEGER NOT NULL DEFAULT 0,
    page_views INTEGER NOT NULL DEFAULT 0,
    searches INTEGER NOT NULL DEFAULT 0,
    zero_result_searches INTEGER NOT NULL DEFAULT 0,
    product_views INTEGER NOT NULL DEFAULT 0,
    seller_contacts INTEGER NOT NULL DEFAULT 0,
    signups_started INTEGER NOT NULL DEFAULT 0,
    signups_completed INTEGER NOT NULL DEFAULT 0,
    listings_published INTEGER NOT NULL DEFAULT 0,
    avg_session_seconds DOUBLE PRECISION NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS ix_analytics_daily_lookup
    ON analytics_daily_summary (metric_date, platform, country, traffic_channel);
