"""Extended PostgreSQL/SQLite-compatible analytics queries for:
1. Registered Visitor Identification & Visitor Profile Drill-Down
2. OTP & Verification Monitoring
3. Password Reset Monitoring & Suspicious Activity Flagging
4. Transactional & Marketing Email Intelligence (with Scanner Filtering)
5. Messaging Metadata Intelligence (Zero Private Message Content)
6. City-Level Geographic Intelligence (10 Dimensions)
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlmodel import Session


def _cutoff(hours: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(hours=max(1, min(hours, 24 * 365)))


class ExtendedAnalyticsRepository:
    # ─── 1. Registered Visitor Identification & Drill-Down Profile ───────────

    def get_live_visitors_table(
        self,
        db: Session,
        *,
        hours: int = 24,
        visitor_type: Optional[str] = None,  # registered | anonymous
        account_type: Optional[str] = None,  # buyer | seller | agent | admin
        country: Optional[str] = None,
        city: Optional[str] = None,
        device_type: Optional[str] = None,
        platform: Optional[str] = None,
        limit: int = 50,
    ) -> Dict[str, Any]:
        since = _cutoff(hours)
        live_cutoff = datetime.now(timezone.utc) - timedelta(minutes=5)
        clauses = ["s.last_seen_at >= :since", "s.is_test = FALSE"]
        params: Dict[str, Any] = {
            "since": since,
            "live_cutoff": live_cutoff,
            "limit": min(max(limit, 5), 200),
        }

        if visitor_type == "registered":
            clauses.append("s.is_registered = TRUE AND s.user_id IS NOT NULL")
        elif visitor_type == "anonymous":
            clauses.append("(s.is_registered = FALSE OR s.user_id IS NULL)")
        if account_type:
            clauses.append("s.account_type = :account_type")
            params["account_type"] = account_type
        if country:
            clauses.append("s.country = :country")
            params["country"] = country
        if city:
            clauses.append("COALESCE(s.city, 'Unknown City') = :city")
            params["city"] = city
        if device_type:
            clauses.append("s.device_type = :device_type")
            params["device_type"] = device_type
        if platform:
            clauses.append("s.platform = :platform")
            params["platform"] = platform

        where_sql = " AND ".join(clauses)

        rows = db.execute(
            text(f"""
                SELECT
                    s.session_id,
                    s.anonymous_id,
                    s.user_id,
                    CASE
                        WHEN s.user_id IS NOT NULL THEN COALESCE(NULLIF(u.full_name, ''), 'Member #' || CAST(s.user_id AS TEXT))
                        ELSE 'Anonymous Visitor'
                    END AS visitor_name,
                    CASE
                        WHEN s.user_id IS NOT NULL THEN
                            CASE
                                WHEN u.is_admin = TRUE THEN 'admin'
                                WHEN u.is_agent = TRUE THEN 'agent'
                                WHEN u.business_name IS NOT NULL AND u.business_name != '' THEN 'seller'
                                ELSE COALESCE(NULLIF(s.account_type, 'anonymous'), 'buyer')
                            END
                        ELSE 'anonymous'
                    END AS account_type,
                    u.created_at AS registration_date,
                    CASE
                        WHEN s.user_id IS NULL THEN 'anonymous'
                        WHEN u.is_suspended = TRUE THEN 'suspended'
                        WHEN u.is_active = TRUE THEN 'active'
                        ELSE 'inactive'
                    END AS account_status,
                    CASE WHEN s.last_seen_at >= :live_cutoff THEN 'Live' ELSE 'Recent' END AS session_status,
                    s.is_registered,
                    s.platform,
                    s.device_type,
                    s.started_at AS first_seen_at,
                    s.last_seen_at AS last_activity_at,
                    s.country,
                    COALESCE(s.city, 'Unknown City') AS city,
                    COALESCE(s.current_activity, 'Browsing') AS current_activity,
                    s.last_page,
                    s.page_views,
                    s.searches_count,
                    s.products_viewed_count,
                    s.event_count
                FROM analytics_session s
                LEFT JOIN "user" u ON u.id = s.user_id
                WHERE {where_sql}
                ORDER BY s.last_seen_at DESC
                LIMIT :limit
            """),
            params,
        ).mappings().all()

        return {
            "window_hours": hours,
            "visitors": [dict(r) for r in rows],
            "total_returned": len(rows),
        }

    def get_visitor_activity_profile(self, db: Session, visitor_key: str) -> Dict[str, Any]:
        """Return authorized visitor profile & permitted activity history by user_id or anonymous_id."""
        is_uid = visitor_key.isdigit()
        if is_uid:
            uid = int(visitor_key)
            user_row = db.execute(
                text("""
                    SELECT id, full_name, business_name, is_active, is_suspended, is_admin, is_agent,
                           is_verified, verified_level, created_at
                    FROM "user" WHERE id = :uid
                """),
                {"uid": uid},
            ).mappings().first()

            agg = db.execute(
                text("""
                    SELECT
                        COUNT(*) AS sessions_count,
                        COALESCE(SUM(page_views), 0) AS total_page_views,
                        COALESCE(SUM(searches_count), 0) AS total_searches,
                        COALESCE(SUM(products_viewed_count), 0) AS total_products_viewed,
                        MIN(started_at) AS first_seen_at,
                        MAX(last_seen_at) AS last_activity_at
                    FROM analytics_session
                    WHERE user_id = :uid AND is_test = FALSE
                """),
                {"uid": uid},
            ).mappings().first()

            events = db.execute(
                text("""
                    SELECT event_id, event_name, platform, country, COALESCE(city, 'Unknown City') AS city,
                           page_url, listing_id, category_name, occurred_at
                    FROM visitor_analytics_event
                    WHERE user_id = :uid AND is_test = FALSE AND event_name != 'heartbeat'
                    ORDER BY occurred_at DESC
                    LIMIT 100
                """),
                {"uid": uid},
            ).mappings().all()

            searches = db.execute(
                text("""
                    SELECT query_normalized AS query, results_count, is_zero_result,
                           opened_product, contacted_seller, searched_at
                    FROM analytics_search_log
                    WHERE user_id = :uid AND is_test = FALSE
                    ORDER BY searched_at DESC
                    LIMIT 50
                """),
                {"uid": uid},
            ).mappings().all()

            return {
                "visitor_type": "registered",
                "account": dict(user_row) if user_row else None,
                "summary": dict(agg) if agg else {},
                "recent_events": [dict(r) for r in events],
                "recent_searches": [dict(r) for r in searches],
            }

        agg = db.execute(
            text("""
                SELECT
                    COUNT(*) AS sessions_count,
                    COALESCE(SUM(page_views), 0) AS total_page_views,
                    COALESCE(SUM(searches_count), 0) AS total_searches,
                    COALESCE(SUM(products_viewed_count), 0) AS total_products_viewed,
                    MIN(started_at) AS first_seen_at,
                    MAX(last_seen_at) AS last_activity_at
                FROM analytics_session
                WHERE anonymous_id = :aid AND is_test = FALSE
            """),
            {"aid": visitor_key},
        ).mappings().first()

        events = db.execute(
            text("""
                SELECT event_id, event_name, platform, country, COALESCE(city, 'Unknown City') AS city,
                       page_url, listing_id, category_name, occurred_at
                FROM visitor_analytics_event
                WHERE anonymous_id = :aid AND is_test = FALSE AND event_name != 'heartbeat'
                ORDER BY occurred_at DESC
                LIMIT 100
            """),
            {"aid": visitor_key},
        ).mappings().all()

        searches = db.execute(
            text("""
                SELECT query_normalized AS query, results_count, is_zero_result,
                       opened_product, contacted_seller, searched_at
                FROM analytics_search_log
                WHERE anonymous_id = :aid AND is_test = FALSE
                ORDER BY searched_at DESC
                LIMIT 50
            """),
            {"aid": visitor_key},
        ).mappings().all()

        return {
            "visitor_type": "anonymous",
            "anonymous_id": visitor_key,
            "summary": dict(agg) if agg else {},
            "recent_events": [dict(r) for r in events],
            "recent_searches": [dict(r) for r in searches],
        }

    # ─── 2. OTP & Verification Monitoring ────────────────────────────────────

    def get_otp_intelligence(
        self,
        db: Session,
        *,
        hours: int = 168,
        purpose: Optional[str] = None,
        channel: Optional[str] = None,
        platform: Optional[str] = None,
    ) -> Dict[str, Any]:
        since = _cutoff(hours)
        clauses = ["occurred_at >= :since", "is_test = FALSE"]
        params: Dict[str, Any] = {"since": since}
        if purpose:
            clauses.append("purpose = :purpose")
            params["purpose"] = purpose
        if channel:
            clauses.append("channel = :channel")
            params["channel"] = channel
        if platform:
            clauses.append("platform = :platform")
            params["platform"] = platform
        where_sql = " AND ".join(clauses)

        summary = db.execute(
            text(f"""
                SELECT
                    COUNT(*) FILTER (WHERE event_name IN ('otp_requested', 'otp_resent')) AS codes_requested,
                    COUNT(*) FILTER (WHERE event_name = 'otp_generated') AS codes_generated,
                    COUNT(*) FILTER (WHERE event_name = 'otp_dispatch_succeeded') AS codes_dispatched,
                    COUNT(*) FILTER (WHERE event_name = 'otp_delivery_confirmed') AS codes_delivered_confirmed,
                    COUNT(*) FILTER (WHERE event_name = 'otp_delivery_failed') AS delivery_failures,
                    COUNT(*) FILTER (WHERE event_name = 'otp_verification_attempted') AS verification_attempts,
                    COUNT(*) FILTER (WHERE event_name = 'otp_verification_succeeded') AS verification_succeeded,
                    COUNT(*) FILTER (WHERE event_name = 'otp_verification_failed') AS verification_failed,
                    COUNT(*) FILTER (WHERE event_name = 'otp_expired') AS codes_expired,
                    COUNT(*) FILTER (WHERE event_name = 'otp_resent') AS resend_requests,
                    COALESCE(AVG(latency_seconds) FILTER (WHERE event_name = 'otp_verification_succeeded'), 0) AS avg_verification_seconds
                FROM analytics_otp_event
                WHERE {where_sql}
            """),
            params,
        ).mappings().first()

        s_dict = dict(summary) if summary else {}
        req_count = int(s_dict.get("codes_requested") or 0)
        ver_ok = int(s_dict.get("verification_succeeded") or 0)
        s_dict["verification_conversion_pct"] = round((ver_ok / req_count) * 100, 1) if req_count > 0 else 0.0

        by_purpose = db.execute(
            text(f"""
                SELECT
                    purpose,
                    COUNT(*) FILTER (WHERE event_name IN ('otp_requested', 'otp_resent')) AS requested,
                    COUNT(*) FILTER (WHERE event_name = 'otp_dispatch_succeeded') AS dispatched,
                    COUNT(*) FILTER (WHERE event_name = 'otp_delivery_confirmed') AS delivered,
                    COUNT(*) FILTER (WHERE event_name = 'otp_delivery_failed') AS delivery_failed,
                    COUNT(*) FILTER (WHERE event_name = 'otp_verification_succeeded') AS verified,
                    COUNT(*) FILTER (WHERE event_name = 'otp_verification_failed') AS verify_failed
                FROM analytics_otp_event
                WHERE {where_sql}
                GROUP BY purpose
                ORDER BY requested DESC
            """),
            params,
        ).mappings().all()

        by_provider = db.execute(
            text(f"""
                SELECT
                    provider,
                    channel,
                    COUNT(*) FILTER (WHERE event_name = 'otp_dispatch_succeeded') AS dispatched,
                    COUNT(*) FILTER (WHERE event_name = 'otp_delivery_confirmed') AS delivered_confirmed,
                    COUNT(*) FILTER (WHERE event_name = 'otp_delivery_failed') AS delivery_failures
                FROM analytics_otp_event
                WHERE {where_sql}
                GROUP BY provider, channel
                ORDER BY delivery_failures DESC, dispatched DESC
            """),
            params,
        ).mappings().all()

        failures_by_geo = db.execute(
            text(f"""
                SELECT
                    country,
                    COALESCE(city, 'Unknown City') AS city,
                    platform,
                    COUNT(*) FILTER (WHERE event_name = 'otp_delivery_failed') AS delivery_failures,
                    COUNT(*) FILTER (WHERE event_name = 'otp_verification_failed') AS verification_failures
                FROM analytics_otp_event
                WHERE {where_sql} AND event_name IN ('otp_delivery_failed', 'otp_verification_failed')
                GROUP BY country, COALESCE(city, 'Unknown City'), platform
                ORDER BY (COUNT(*)) DESC
                LIMIT 30
            """),
            params,
        ).mappings().all()

        return {
            "window_hours": hours,
            "summary": s_dict,
            "by_purpose": [dict(r) for r in by_purpose],
            "by_provider": [dict(r) for r in by_provider],
            "failures_by_geo_and_platform": [dict(r) for r in failures_by_geo],
        }

    # ─── 3. Password Reset Monitoring & Anomaly Flagging ─────────────────────

    def get_password_reset_intelligence(self, db: Session, *, hours: int = 168) -> Dict[str, Any]:
        since = _cutoff(hours)
        params = {"since": since}

        summary = db.execute(
            text("""
                SELECT
                    COUNT(*) FILTER (WHERE event_name = 'password_reset_requested') AS reset_requests,
                    COUNT(*) FILTER (WHERE event_name = 'otp_dispatch_succeeded') AS emails_sent,
                    COUNT(*) FILTER (WHERE event_name = 'otp_delivery_confirmed') AS emails_delivered,
                    COUNT(*) FILTER (WHERE event_name = 'otp_delivery_failed') AS delivery_failures,
                    COUNT(*) FILTER (WHERE event_name = 'otp_verification_attempted') AS verification_attempts,
                    COUNT(*) FILTER (WHERE event_name = 'password_reset_completed') AS successful_resets,
                    COUNT(*) FILTER (WHERE event_name = 'password_reset_failed') AS failed_attempts,
                    COUNT(*) FILTER (WHERE event_name = 'password_reset_expired') AS expired_codes,
                    COALESCE(AVG(latency_seconds) FILTER (WHERE event_name = 'password_reset_completed'), 0) AS avg_completion_seconds
                FROM analytics_otp_event
                WHERE occurred_at >= :since AND is_test = FALSE AND purpose = 'password_reset'
            """),
            params,
        ).mappings().first()

        by_geo = db.execute(
            text("""
                SELECT
                    country,
                    COALESCE(city, 'Unknown City') AS city,
                    platform,
                    COUNT(*) FILTER (WHERE event_name = 'password_reset_requested') AS requests,
                    COUNT(*) FILTER (WHERE event_name = 'password_reset_completed') AS completed,
                    COUNT(*) FILTER (WHERE event_name IN ('password_reset_failed', 'password_reset_expired')) AS failed
                FROM analytics_otp_event
                WHERE occurred_at >= :since AND is_test = FALSE AND purpose = 'password_reset'
                GROUP BY country, COALESCE(city, 'Unknown City'), platform
                ORDER BY requests DESC
                LIMIT 30
            """),
            params,
        ).mappings().all()

        suspicious = db.execute(
            text("""
                SELECT
                    identifier_hash,
                    MAX(user_id) AS user_id,
                    COUNT(*) FILTER (WHERE event_name = 'password_reset_requested') AS request_count,
                    COUNT(*) FILTER (WHERE event_name IN ('password_reset_failed', 'password_reset_expired')) AS failure_count,
                    MAX(country) AS country,
                    MAX(city) AS city,
                    MAX(occurred_at) AS last_event_at
                FROM analytics_otp_event
                WHERE occurred_at >= :since AND is_test = FALSE AND purpose = 'password_reset'
                GROUP BY identifier_hash
                HAVING COUNT(*) FILTER (WHERE event_name = 'password_reset_requested') >= 3
                    OR COUNT(*) FILTER (WHERE event_name IN ('password_reset_failed', 'password_reset_expired')) >= 3
                ORDER BY request_count DESC, failure_count DESC
                LIMIT 25
            """),
            params,
        ).mappings().all()

        return {
            "window_hours": hours,
            "summary": dict(summary) if summary else {},
            "by_location_and_platform": [dict(r) for r in by_geo],
            "suspicious_activity_flags": [dict(r) for r in suspicious],
        }

    # ─── 4. Transactional & Marketing Email Intelligence ─────────────────────

    def get_transactional_email_intelligence(self, db: Session, *, hours: int = 168) -> Dict[str, Any]:
        since = _cutoff(hours)
        params = {"since": since}

        summary = db.execute(
            text("""
                SELECT
                    COUNT(*) FILTER (WHERE event_type = 'queued') AS queued,
                    COUNT(*) FILTER (WHERE event_type = 'accepted') AS accepted_by_provider,
                    COUNT(*) FILTER (WHERE event_type = 'delivered') AS delivered_confirmed,
                    COUNT(*) FILTER (WHERE event_type = 'bounced') AS bounced,
                    COUNT(*) FILTER (WHERE event_type = 'failed') AS failed,
                    COUNT(*) FILTER (WHERE event_type = 'deferred') AS deferred,
                    COUNT(*) FILTER (WHERE event_type = 'complained') AS complained,
                    COUNT(*) FILTER (WHERE event_type = 'opened') AS measured_opens_total,
                    COUNT(*) FILTER (WHERE event_type = 'opened' AND is_automated_scanner = FALSE) AS measured_opens_non_scanner,
                    COUNT(*) FILTER (WHERE event_type = 'clicked') AS clicks_total,
                    COUNT(*) FILTER (WHERE event_type = 'clicked' AND is_automated_scanner = FALSE) AS clicks_non_scanner
                FROM analytics_email_event
                WHERE occurred_at >= :since AND is_test = FALSE AND email_scope = 'transactional'
            """),
            params,
        ).mappings().first()

        by_category = db.execute(
            text("""
                SELECT
                    email_category,
                    provider,
                    COUNT(*) FILTER (WHERE event_type = 'accepted') AS accepted,
                    COUNT(*) FILTER (WHERE event_type = 'delivered') AS delivered,
                    COUNT(*) FILTER (WHERE event_type = 'bounced') AS bounced,
                    COUNT(*) FILTER (WHERE event_type = 'failed') AS failed,
                    COUNT(*) FILTER (WHERE event_type = 'opened' AND is_automated_scanner = FALSE) AS measured_opens,
                    COUNT(*) FILTER (WHERE event_type = 'clicked' AND is_automated_scanner = FALSE) AS clicks
                FROM analytics_email_event
                WHERE occurred_at >= :since AND is_test = FALSE AND email_scope = 'transactional'
                GROUP BY email_category, provider
                ORDER BY accepted DESC
            """),
            params,
        ).mappings().all()

        return {
            "window_hours": hours,
            "tracking_note": "Opens represent measured opens (excluding flagged automated privacy proxies/scanners where detectable), not guaranteed human reads.",
            "summary": dict(summary) if summary else {},
            "by_category_and_provider": [dict(r) for r in by_category],
        }

    def get_marketing_campaigns_intelligence(
        self,
        db: Session,
        *,
        hours: int = 720,
        campaign_id: Optional[str] = None,
        limit: int = 50,
    ) -> Dict[str, Any]:
        since = _cutoff(hours)
        clauses = ["e.occurred_at >= :since", "e.is_test = FALSE", "e.email_scope = 'marketing'"]
        params: Dict[str, Any] = {"since": since, "limit": min(max(limit, 5), 200)}
        if campaign_id:
            clauses.append("e.campaign_id = :campaign_id")
            params["campaign_id"] = campaign_id
        where_sql = " AND ".join(clauses)

        campaigns = db.execute(
            text(f"""
                SELECT
                    COALESCE(e.campaign_id, 'general') AS campaign_id,
                    COALESCE(MAX(e.campaign_name), COALESCE(e.campaign_id, 'General Marketing')) AS campaign_name,
                    MAX(e.email_subject) AS email_subject,
                    COUNT(DISTINCT COALESCE(CAST(e.user_id AS TEXT), e.recipient_hash)) AS recipient_count,
                    COUNT(*) FILTER (WHERE e.event_type = 'queued') AS queued,
                    COUNT(*) FILTER (WHERE e.event_type = 'accepted') AS sent_accepted,
                    COUNT(*) FILTER (WHERE e.event_type = 'delivered') AS delivered,
                    COUNT(*) FILTER (WHERE e.event_type = 'bounced') AS bounced,
                    COUNT(*) FILTER (WHERE e.event_type IN ('failed', 'rejected')) AS failed_or_rejected,
                    COUNT(*) FILTER (WHERE e.event_type = 'opened') AS measured_opens_total,
                    COUNT(DISTINCT COALESCE(CAST(e.user_id AS TEXT), e.recipient_hash)) FILTER (WHERE e.event_type = 'opened' AND e.is_automated_scanner = FALSE) AS unique_measured_opens,
                    COUNT(*) FILTER (WHERE e.event_type = 'clicked' AND e.is_automated_scanner = FALSE) AS links_clicked,
                    COUNT(DISTINCT COALESCE(CAST(e.user_id AS TEXT), e.recipient_hash)) FILTER (WHERE e.event_type = 'clicked' AND e.is_automated_scanner = FALSE) AS unique_measured_clicks,
                    COUNT(*) FILTER (WHERE e.event_type = 'unsubscribed') AS unsubscribes,
                    COUNT(*) FILTER (WHERE e.event_type = 'complained') AS spam_complaints
                FROM analytics_email_event e
                WHERE {where_sql}
                GROUP BY COALESCE(e.campaign_id, 'general')
                ORDER BY sent_accepted DESC
                LIMIT :limit
            """),
            params,
        ).mappings().all()

        # Individual recipient engagement report (restricted admin access, joins "user")
        recipients = db.execute(
            text(f"""
                SELECT
                    e.user_id,
                    COALESCE(NULLIF(u.full_name, ''), 'Recipient #' || COALESCE(CAST(e.user_id AS TEXT), SUBSTR(e.recipient_hash, 1, 8))) AS registered_name,
                    u.email AS email_address,
                    COALESCE(e.campaign_id, 'general') AS campaign_id,
                    MAX(e.campaign_name) AS campaign_name,
                    CASE
                        WHEN COUNT(*) FILTER (WHERE e.event_type = 'bounced') > 0 THEN 'bounced'
                        WHEN COUNT(*) FILTER (WHERE e.event_type = 'delivered') > 0 THEN 'delivered'
                        WHEN COUNT(*) FILTER (WHERE e.event_type = 'accepted') > 0 THEN 'accepted'
                        WHEN COUNT(*) FILTER (WHERE e.event_type = 'failed') > 0 THEN 'failed'
                        ELSE 'queued'
                    END AS delivery_status,
                    MIN(e.occurred_at) FILTER (WHERE e.event_type = 'opened' AND e.is_automated_scanner = FALSE) AS first_measured_open,
                    MAX(e.occurred_at) FILTER (WHERE e.event_type = 'opened' AND e.is_automated_scanner = FALSE) AS last_measured_open,
                    COUNT(*) FILTER (WHERE e.event_type = 'opened' AND e.is_automated_scanner = FALSE) AS measured_opens_count,
                    COUNT(*) FILTER (WHERE e.event_type = 'clicked' AND e.is_automated_scanner = FALSE) AS clicks_count,
                    MAX(e.occurred_at) FILTER (WHERE e.event_type = 'clicked' AND e.is_automated_scanner = FALSE) AS last_click_at,
                    CASE WHEN COUNT(*) FILTER (WHERE e.event_type = 'unsubscribed') > 0 THEN TRUE ELSE FALSE END AS unsubscribed
                FROM analytics_email_event e
                LEFT JOIN "user" u ON u.id = e.user_id
                WHERE {where_sql}
                GROUP BY e.user_id, u.full_name, u.email, COALESCE(e.campaign_id, 'general'), e.recipient_hash
                ORDER BY measured_opens_count DESC, clicks_count DESC
                LIMIT :limit
            """),
            params,
        ).mappings().all()

        return {
            "window_hours": hours,
            "tracking_note": "Opens are measured opens (excluding automated scanners/Apple Mail Privacy Protection where detected), not confirmed human reads.",
            "campaigns": [dict(r) for r in campaigns],
            "recipient_engagement": [dict(r) for r in recipients],
        }

    # ─── 5. Messaging Metadata Intelligence (Zero Private Message Text) ──────

    def get_messaging_intelligence(
        self,
        db: Session,
        *,
        hours: int = 168,
        country: Optional[str] = None,
        city: Optional[str] = None,
        platform: Optional[str] = None,
        limit: int = 40,
    ) -> Dict[str, Any]:
        since = _cutoff(hours)
        clauses = ["m.occurred_at >= :since", "m.is_test = FALSE"]
        params: Dict[str, Any] = {"since": since, "limit": min(max(limit, 5), 100)}
        if country:
            clauses.append("m.sender_country = :country")
            params["country"] = country
        if city:
            clauses.append("m.sender_city = :city")
            params["city"] = city
        if platform:
            clauses.append("m.platform = :platform")
            params["platform"] = platform
        where_sql = " AND ".join(clauses)

        summary = db.execute(
            text(f"""
                SELECT
                    COUNT(*) FILTER (WHERE m.event_name = 'message_sent') AS total_messages_sent,
                    COUNT(DISTINCT m.sender_user_id) FILTER (WHERE m.event_name = 'message_sent') AS unique_active_senders,
                    COUNT(DISTINCT m.recipient_user_id) FILTER (WHERE m.event_name = 'message_sent') AS unique_active_recipients,
                    COUNT(DISTINCT m.conversation_id) AS total_conversations,
                    COUNT(*) FILTER (WHERE m.event_name = 'conversation_started') AS new_conversations,
                    COUNT(*) FILTER (WHERE m.event_name = 'message_sent' AND m.sender_account_type = 'buyer' AND m.recipient_account_type = 'seller') AS buyer_to_seller_messages,
                    COUNT(*) FILTER (WHERE m.event_name = 'message_sent' AND m.sender_account_type = 'seller' AND m.recipient_account_type = 'buyer') AS seller_to_buyer_messages,
                    COUNT(*) FILTER (WHERE m.event_name = 'message_failed') AS delivery_failures,
                    COUNT(*) FILTER (WHERE m.event_name = 'message_delivered') AS messages_delivered,
                    COUNT(*) FILTER (WHERE m.event_name = 'message_read') AS read_events,
                    COALESCE(AVG(m.response_time_seconds) FILTER (WHERE m.response_time_seconds IS NOT NULL), 0) AS avg_response_time_seconds
                FROM analytics_message_event m
                WHERE {where_sql}
            """),
            params,
        ).mappings().first()

        relationships = db.execute(
            text(f"""
                SELECT
                    m.conversation_id,
                    m.sender_user_id,
                    COALESCE(NULLIF(us.full_name, ''), 'Member #' || CAST(m.sender_user_id AS TEXT)) AS sender_name,
                    MAX(m.sender_account_type) AS sender_account_type,
                    m.recipient_user_id,
                    COALESCE(NULLIF(ur.full_name, ''), 'Member #' || CAST(m.recipient_user_id AS TEXT)) AS recipient_name,
                    MAX(m.recipient_account_type) AS recipient_account_type,
                    COUNT(*) FILTER (WHERE m.event_name = 'message_sent') AS message_count,
                    MAX(m.occurred_at) AS last_message_at,
                    CASE
                        WHEN COUNT(*) FILTER (WHERE m.event_name = 'message_read') > 0 THEN 'Read'
                        WHEN COUNT(*) FILTER (WHERE m.event_name = 'message_delivered') > 0 THEN 'Delivered'
                        WHEN COUNT(*) FILTER (WHERE m.event_name = 'message_failed') > 0 THEN 'Failed'
                        ELSE 'Sent'
                    END AS status
                FROM analytics_message_event m
                LEFT JOIN "user" us ON us.id = m.sender_user_id
                LEFT JOIN "user" ur ON ur.id = m.recipient_user_id
                WHERE {where_sql}
                GROUP BY m.conversation_id, m.sender_user_id, us.full_name, m.recipient_user_id, ur.full_name
                ORDER BY last_message_at DESC
                LIMIT :limit
            """),
            params,
        ).mappings().all()

        by_city = db.execute(
            text(f"""
                SELECT
                    m.sender_country AS country,
                    COALESCE(m.sender_city, 'Unknown City') AS city,
                    m.platform,
                    COUNT(*) FILTER (WHERE m.event_name = 'message_sent') AS messages_sent,
                    COUNT(DISTINCT m.conversation_id) AS conversations
                FROM analytics_message_event m
                WHERE {where_sql}
                GROUP BY m.sender_country, COALESCE(m.sender_city, 'Unknown City'), m.platform
                ORDER BY messages_sent DESC
                LIMIT 30
            """),
            params,
        ).mappings().all()

        return {
            "window_hours": hours,
            "privacy_note": "Metadata only — private message bodies and attachment contents are never stored or returned.",
            "summary": dict(summary) if summary else {},
            "communication_relationships": [dict(r) for r in relationships],
            "by_city_and_platform": [dict(r) for r in by_city],
        }

    def get_conversation_metadata_timeline(self, db: Session, conversation_id: int) -> Dict[str, Any]:
        """Metadata-only conversation history (sender, recipient, timestamps, delivery/read states — ZERO text)."""
        events = db.execute(
            text("""
                SELECT
                    m.event_id,
                    m.event_name,
                    m.message_id,
                    m.sender_user_id,
                    COALESCE(NULLIF(us.full_name, ''), 'Member #' || CAST(m.sender_user_id AS TEXT)) AS sender_name,
                    m.sender_account_type,
                    m.recipient_user_id,
                    COALESCE(NULLIF(ur.full_name, ''), 'Member #' || CAST(m.recipient_user_id AS TEXT)) AS recipient_name,
                    m.recipient_account_type,
                    m.delivery_status,
                    m.has_attachment,
                    m.platform,
                    m.sender_city,
                    m.read_at,
                    m.response_time_seconds,
                    m.occurred_at
                FROM analytics_message_event m
                LEFT JOIN "user" us ON us.id = m.sender_user_id
                LEFT JOIN "user" ur ON ur.id = m.recipient_user_id
                WHERE m.conversation_id = :cid AND m.is_test = FALSE
                ORDER BY m.occurred_at ASC
                LIMIT 200
            """),
            {"cid": conversation_id},
        ).mappings().all()

        return {
            "conversation_id": conversation_id,
            "privacy_note": "Metadata only — private message contents are strictly excluded.",
            "events": [dict(r) for r in events],
        }

    # ─── 6. City-Level Geographic Intelligence (All 10 Dimensions) ───────────

    def get_city_intelligence(
        self,
        db: Session,
        *,
        hours: int = 168,
        country: Optional[str] = None,
        city: Optional[str] = None,
        platform: Optional[str] = None,
        account_type: Optional[str] = None,
        limit: int = 40,
    ) -> Dict[str, Any]:
        since = _cutoff(hours)
        live_cutoff = datetime.now(timezone.utc) - timedelta(minutes=5)
        s_clauses = ["started_at >= :since", "is_test = FALSE"]
        params: Dict[str, Any] = {
            "since": since,
            "live_cutoff": live_cutoff,
            "limit": min(max(limit, 5), 100),
        }
        if country:
            s_clauses.append("country = :country")
            params["country"] = country
        if city:
            s_clauses.append("COALESCE(city, 'Unknown City') = :city")
            params["city"] = city
        if platform:
            s_clauses.append("platform = :platform")
            params["platform"] = platform
        if account_type:
            s_clauses.append("account_type = :account_type")
            params["account_type"] = account_type
        s_where = " AND ".join(s_clauses)

        city_visitors = db.execute(
            text(f"""
                SELECT
                    country,
                    COALESCE(region, 'Unknown') AS region,
                    COALESCE(city, 'Unknown City') AS city,
                    AVG(latitude) AS latitude,
                    AVG(longitude) AS longitude,
                    COUNT(*) FILTER (WHERE last_seen_at >= :live_cutoff) AS live_sessions,
                    COUNT(*) AS total_sessions,
                    COUNT(DISTINCT anonymous_id) AS unique_visitors,
                    COUNT(DISTINCT user_id) FILTER (WHERE is_registered = TRUE) AS registered_visitors,
                    COUNT(DISTINCT anonymous_id) FILTER (WHERE is_registered = FALSE) AS anonymous_visitors,
                    COUNT(*) FILTER (WHERE account_type = 'buyer') AS buyer_sessions,
                    COUNT(*) FILTER (WHERE account_type = 'seller') AS seller_sessions,
                    COALESCE(SUM(searches_count), 0) AS searches,
                    COALESCE(SUM(products_viewed_count), 0) AS products_viewed
                FROM analytics_session
                WHERE {s_where}
                GROUP BY country, COALESCE(region, 'Unknown'), COALESCE(city, 'Unknown City')
                ORDER BY total_sessions DESC
                LIMIT :limit
            """),
            params,
        ).mappings().all()

        searches_by_city = db.execute(
            text("""
                SELECT
                    country,
                    COALESCE(city, 'Unknown City') AS city,
                    COUNT(*) AS total_searches,
                    COUNT(*) FILTER (WHERE is_zero_result = TRUE) AS zero_result_searches
                FROM analytics_search_log
                WHERE searched_at >= :since AND is_test = FALSE
                GROUP BY country, COALESCE(city, 'Unknown City')
                ORDER BY total_searches DESC
                LIMIT :limit
            """),
            params,
        ).mappings().all()

        conversion_by_city = db.execute(
            text("""
                SELECT
                    country,
                    COALESCE(city, 'Unknown City') AS city,
                    COUNT(DISTINCT session_id) FILTER (WHERE event_name = 'sign_up_started') AS signups_started,
                    COUNT(DISTINCT session_id) FILTER (WHERE event_name = 'sign_up_completed') AS signups_completed,
                    COUNT(*) FILTER (WHERE event_name IN ('view_item', 'listing_viewed')) AS product_views,
                    COUNT(*) FILTER (WHERE event_name = 'listing_published') AS seller_listings_published
                FROM visitor_analytics_event
                WHERE occurred_at >= :since AND is_test = FALSE
                GROUP BY country, COALESCE(city, 'Unknown City')
                ORDER BY product_views DESC, signups_completed DESC
                LIMIT :limit
            """),
            params,
        ).mappings().all()

        messaging_by_city = db.execute(
            text("""
                SELECT
                    sender_country AS country,
                    COALESCE(sender_city, 'Unknown City') AS city,
                    COUNT(*) FILTER (WHERE event_name = 'message_sent') AS messages_sent,
                    COUNT(DISTINCT conversation_id) AS conversations
                FROM analytics_message_event
                WHERE occurred_at >= :since AND is_test = FALSE
                GROUP BY sender_country, COALESCE(sender_city, 'Unknown City')
                ORDER BY messages_sent DESC
                LIMIT :limit
            """),
            params,
        ).mappings().all()

        campaign_by_city = db.execute(
            text("""
                SELECT
                    country,
                    COALESCE(city, 'Unknown City') AS city,
                    COUNT(*) FILTER (WHERE event_type = 'opened' AND is_automated_scanner = FALSE) AS measured_opens,
                    COUNT(*) FILTER (WHERE event_type = 'clicked' AND is_automated_scanner = FALSE) AS clicks
                FROM analytics_email_event
                WHERE occurred_at >= :since AND is_test = FALSE AND email_scope = 'marketing'
                GROUP BY country, COALESCE(city, 'Unknown City')
                ORDER BY clicks DESC, measured_opens DESC
                LIMIT :limit
            """),
            params,
        ).mappings().all()

        return {
            "window_hours": hours,
            "location_note": "IP-based approximate city location only; unavailable cities are labeled 'Unknown City'.",
            "cities_overview": [dict(r) for r in city_visitors],
            "searches_by_city": [dict(r) for r in searches_by_city],
            "conversion_and_activity_by_city": [dict(r) for r in conversion_by_city],
            "messaging_by_city": [dict(r) for r in messaging_by_city],
            "campaign_engagement_by_city": [dict(r) for r in campaign_by_city],
        }


extended_analytics_repository = ExtendedAnalyticsRepository()
