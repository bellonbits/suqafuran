"""Background aggregation and retention enforcement for Visitor Intelligence."""

from datetime import date, datetime, timedelta, timezone
import logging
from typing import Dict

from sqlalchemy import text
from sqlmodel import Session

from app.db.session import Session as DbSession, engine

logger = logging.getLogger(__name__)

# Documented data retention policy (days)
RETENTION_RAW_EVENTS_DAYS = 90
RETENTION_SEARCH_LOGS_DAYS = 180
RETENTION_SESSIONS_DAYS = 180
RETENTION_DAILY_SUMMARY_DAYS = 730


def aggregate_daily_summary(target_date: date | None = None) -> Dict[str, int]:
    """Compute idempotent daily rollups into analytics_daily_summary for fast Grafana queries."""
    day = target_date or datetime.now(timezone.utc).date()
    day_start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    day_end = day_start + timedelta(days=1)

    with DbSession(engine) as db:
        rows = db.execute(
            text("""
                WITH sess AS (
                    SELECT
                        platform,
                        country,
                        traffic_channel,
                        COUNT(*) AS total_sessions,
                        COUNT(DISTINCT anonymous_id) AS unique_visitors,
                        COUNT(*) FILTER (WHERE is_returning = FALSE) AS new_visitors,
                        COUNT(*) FILTER (WHERE is_returning = TRUE) AS returning_visitors,
                        COUNT(*) FILTER (WHERE is_registered = TRUE) AS registered_sessions,
                        COALESCE(SUM(page_views), 0) AS page_views,
                        COALESCE(AVG(duration_seconds), 0) AS avg_session_seconds
                    FROM analytics_session
                    WHERE started_at >= :start AND started_at < :end AND is_test = FALSE
                    GROUP BY platform, country, traffic_channel
                ),
                ev AS (
                    SELECT
                        platform,
                        country,
                        traffic_channel,
                        COUNT(*) FILTER (WHERE event_name IN ('search', 'search_results', 'search_no_results')) AS searches,
                        COUNT(*) FILTER (WHERE event_name = 'search_no_results') AS zero_result_searches,
                        COUNT(*) FILTER (WHERE event_name IN ('view_item', 'listing_viewed')) AS product_views,
                        COUNT(*) FILTER (WHERE event_name = 'contact_seller') AS seller_contacts,
                        COUNT(*) FILTER (WHERE event_name = 'sign_up_started') AS signups_started,
                        COUNT(*) FILTER (WHERE event_name = 'sign_up_completed') AS signups_completed,
                        COUNT(*) FILTER (WHERE event_name = 'listing_published') AS listings_published
                    FROM visitor_analytics_event
                    WHERE occurred_at >= :start AND occurred_at < :end AND is_test = FALSE
                    GROUP BY platform, country, traffic_channel
                )
                SELECT
                    s.platform, s.country, s.traffic_channel,
                    s.total_sessions, s.unique_visitors, s.new_visitors, s.returning_visitors,
                    s.registered_sessions, s.page_views, s.avg_session_seconds,
                    COALESCE(e.searches, 0) AS searches,
                    COALESCE(e.zero_result_searches, 0) AS zero_result_searches,
                    COALESCE(e.product_views, 0) AS product_views,
                    COALESCE(e.seller_contacts, 0) AS seller_contacts,
                    COALESCE(e.signups_started, 0) AS signups_started,
                    COALESCE(e.signups_completed, 0) AS signups_completed,
                    COALESCE(e.listings_published, 0) AS listings_published
                FROM sess s
                LEFT JOIN ev e
                  ON e.platform = s.platform
                 AND e.country = s.country
                 AND e.traffic_channel = s.traffic_channel
            """),
            {"start": day_start, "end": day_end},
        ).mappings().all()

        upserted = 0
        for r in rows:
            db.execute(
                text("""
                    INSERT INTO analytics_daily_summary (
                        id, metric_date, platform, country, traffic_channel,
                        total_sessions, unique_visitors, new_visitors, returning_visitors,
                        registered_sessions, page_views, searches, zero_result_searches,
                        product_views, seller_contacts, signups_started, signups_completed,
                        listings_published, avg_session_seconds, updated_at
                    ) VALUES (
                        gen_random_uuid()::text, :metric_date, :platform, :country, :traffic_channel,
                        :total_sessions, :unique_visitors, :new_visitors, :returning_visitors,
                        :registered_sessions, :page_views, :searches, :zero_result_searches,
                        :product_views, :seller_contacts, :signups_started, :signups_completed,
                        :listings_published, :avg_session_seconds, NOW()
                    )
                    ON CONFLICT (metric_date, platform, country, traffic_channel)
                    DO UPDATE SET
                        total_sessions = EXCLUDED.total_sessions,
                        unique_visitors = EXCLUDED.unique_visitors,
                        new_visitors = EXCLUDED.new_visitors,
                        returning_visitors = EXCLUDED.returning_visitors,
                        registered_sessions = EXCLUDED.registered_sessions,
                        page_views = EXCLUDED.page_views,
                        searches = EXCLUDED.searches,
                        zero_result_searches = EXCLUDED.zero_result_searches,
                        product_views = EXCLUDED.product_views,
                        seller_contacts = EXCLUDED.seller_contacts,
                        signups_started = EXCLUDED.signups_started,
                        signups_completed = EXCLUDED.signups_completed,
                        listings_published = EXCLUDED.listings_published,
                        avg_session_seconds = EXCLUDED.avg_session_seconds,
                        updated_at = NOW()
                """),
                {"metric_date": day, **dict(r)},
            )
            upserted += 1

        db.commit()
    return {"metric_date": str(day), "rows_upserted": upserted}


def purge_expired_analytics() -> Dict[str, int]:
    """Enforce documented retention policy across Visitor Intelligence tables."""
    now = datetime.now(timezone.utc)
    with DbSession(engine) as db:
        ev_del = db.execute(
            text("DELETE FROM visitor_analytics_event WHERE occurred_at < :cut"),
            {"cut": now - timedelta(days=RETENTION_RAW_EVENTS_DAYS)},
        ).rowcount or 0
        search_del = db.execute(
            text("DELETE FROM analytics_search_log WHERE searched_at < :cut"),
            {"cut": now - timedelta(days=RETENTION_SEARCH_LOGS_DAYS)},
        ).rowcount or 0
        sess_del = db.execute(
            text("DELETE FROM analytics_session WHERE last_seen_at < :cut"),
            {"cut": now - timedelta(days=RETENTION_SESSIONS_DAYS)},
        ).rowcount or 0
        daily_del = db.execute(
            text("DELETE FROM analytics_daily_summary WHERE metric_date < :cut"),
            {"cut": (now - timedelta(days=RETENTION_DAILY_SUMMARY_DAYS)).date()},
        ).rowcount or 0
        otp_del = db.execute(
            text("DELETE FROM analytics_otp_event WHERE occurred_at < :cut"),
            {"cut": now - timedelta(days=RETENTION_RAW_EVENTS_DAYS)},
        ).rowcount or 0
        email_del = db.execute(
            text("DELETE FROM analytics_email_event WHERE occurred_at < :cut"),
            {"cut": now - timedelta(days=RETENTION_SESSIONS_DAYS)},
        ).rowcount or 0
        msg_del = db.execute(
            text("DELETE FROM analytics_message_event WHERE occurred_at < :cut"),
            {"cut": now - timedelta(days=RETENTION_SESSIONS_DAYS)},
        ).rowcount or 0
        db.commit()

    return {
        "events_deleted": ev_del,
        "searches_deleted": search_del,
        "sessions_deleted": sess_del,
        "daily_summaries_deleted": daily_del,
        "otp_events_deleted": otp_del,
        "email_events_deleted": email_del,
        "message_events_deleted": msg_del,
    }
