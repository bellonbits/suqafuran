"""Parameterized PostgreSQL analytics repository powering all Visitor Intelligence APIs."""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlmodel import Session


def _cutoff(hours: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(hours=max(1, min(hours, 24 * 365)))


class VisitorAnalyticsRepository:
    def get_overview(self, db: Session, hours: int = 24, platform: Optional[str] = None) -> Dict[str, Any]:
        since = _cutoff(hours)
        plat_sql = "AND platform = :platform" if platform else ""
        params: Dict[str, Any] = {"since": since}
        if platform:
            params["platform"] = platform

        summary = db.execute(
            text(f"""
                SELECT
                    COUNT(*) AS total_sessions,
                    COUNT(DISTINCT anonymous_id) AS unique_visitors,
                    COUNT(*) FILTER (WHERE is_returning = FALSE) AS new_visitors,
                    COUNT(*) FILTER (WHERE is_returning = TRUE) AS returning_visitors,
                    COUNT(*) FILTER (WHERE is_registered = TRUE) AS registered_sessions,
                    COUNT(*) FILTER (WHERE is_registered = FALSE) AS anonymous_sessions,
                    COALESCE(SUM(page_views), 0) AS total_page_views,
                    COALESCE(AVG(duration_seconds), 0) AS avg_session_seconds
                FROM analytics_session
                WHERE started_at >= :since AND is_test = FALSE {plat_sql}
            """),
            params,
        ).mappings().first()

        platforms = db.execute(
            text("""
                SELECT platform, COUNT(*) AS sessions, COUNT(DISTINCT anonymous_id) AS visitors
                FROM analytics_session
                WHERE started_at >= :since AND is_test = FALSE
                GROUP BY platform
                ORDER BY sessions DESC
            """),
            {"since": since},
        ).mappings().all()

        devices = db.execute(
            text(f"""
                SELECT device_type, os_name, browser_name, COUNT(*) AS sessions
                FROM analytics_session
                WHERE started_at >= :since AND is_test = FALSE {plat_sql}
                GROUP BY device_type, os_name, browser_name
                ORDER BY sessions DESC
                LIMIT 20
            """),
            params,
        ).mappings().all()

        return {
            "window_hours": hours,
            "summary": dict(summary) if summary else {},
            "by_platform": [dict(r) for r in platforms],
            "by_device": [dict(r) for r in devices],
        }

    def get_geo(self, db: Session, hours: int = 168, platform: Optional[str] = None) -> Dict[str, Any]:
        since = _cutoff(hours)
        plat_sql = "AND s.platform = :platform" if platform else ""
        params: Dict[str, Any] = {"since": since}
        if platform:
            params["platform"] = platform

        countries = db.execute(
            text(f"""
                SELECT
                    s.country,
                    s.country_code,
                    COUNT(*) AS sessions,
                    COUNT(DISTINCT s.anonymous_id) AS visitors,
                    COALESCE(SUM(s.page_views), 0) AS page_views,
                    COUNT(*) FILTER (WHERE s.is_registered = TRUE) AS registered_sessions,
                    AVG(s.latitude) AS latitude,
                    AVG(s.longitude) AS longitude
                FROM analytics_session s
                WHERE s.started_at >= :since AND s.is_test = FALSE {plat_sql}
                GROUP BY s.country, s.country_code
                ORDER BY sessions DESC
                LIMIT 50
            """),
            params,
        ).mappings().all()

        cities = db.execute(
            text(f"""
                SELECT
                    s.country,
                    COALESCE(s.city, 'Unknown') AS city,
                    COUNT(*) AS sessions,
                    COUNT(DISTINCT s.anonymous_id) AS visitors,
                    AVG(s.latitude) AS latitude,
                    AVG(s.longitude) AS longitude
                FROM analytics_session s
                WHERE s.started_at >= :since AND s.is_test = FALSE {plat_sql}
                GROUP BY s.country, COALESCE(s.city, 'Unknown')
                ORDER BY sessions DESC
                LIMIT 50
            """),
            params,
        ).mappings().all()

        kenya_cities = db.execute(
            text(f"""
                SELECT
                    COALESCE(s.city, 'Unknown') AS city,
                    COALESCE(s.region, 'Unknown') AS region,
                    COUNT(*) AS sessions,
                    COUNT(DISTINCT s.anonymous_id) AS visitors
                FROM analytics_session s
                WHERE s.started_at >= :since AND s.is_test = FALSE
                  AND (s.country_code = 'KE' OR s.country = 'Kenya') {plat_sql}
                GROUP BY COALESCE(s.city, 'Unknown'), COALESCE(s.region, 'Unknown')
                ORDER BY sessions DESC
                LIMIT 30
            """),
            params,
        ).mappings().all()

        geo_conversion = db.execute(
            text("""
                SELECT
                    country,
                    COUNT(DISTINCT session_id) FILTER (WHERE event_name = 'sign_up_started') AS signups_started,
                    COUNT(DISTINCT session_id) FILTER (WHERE event_name = 'sign_up_completed') AS signups_completed
                FROM visitor_analytics_event
                WHERE occurred_at >= :since AND is_test = FALSE
                  AND event_name IN ('sign_up_started', 'sign_up_completed')
                GROUP BY country
                ORDER BY signups_completed DESC, signups_started DESC
                LIMIT 30
            """),
            {"since": since},
        ).mappings().all()

        return {
            "window_hours": hours,
            "countries": [dict(r) for r in countries],
            "cities": [dict(r) for r in cities],
            "kenya_breakdown": [dict(r) for r in kenya_cities],
            "registration_conversion_by_country": [dict(r) for r in geo_conversion],
        }

    def get_searches(
        self,
        db: Session,
        hours: int = 168,
        category: Optional[str] = None,
        country: Optional[str] = None,
        platform: Optional[str] = None,
        limit: int = 30,
    ) -> Dict[str, Any]:
        since = _cutoff(hours)
        clauses = ["searched_at >= :since", "is_test = FALSE"]
        params: Dict[str, Any] = {"since": since, "limit": min(max(limit, 5), 100)}
        if category:
            clauses.append("selected_category = :category")
            params["category"] = category
        if country:
            clauses.append("country = :country")
            params["country"] = country
        if platform:
            clauses.append("platform = :platform")
            params["platform"] = platform
        where_sql = " AND ".join(clauses)

        summary = db.execute(
            text(f"""
                SELECT
                    COUNT(*) AS total_searches,
                    COUNT(DISTINCT query_normalized) AS unique_queries,
                    COUNT(*) FILTER (WHERE is_zero_result = TRUE) AS zero_result_searches,
                    COUNT(*) FILTER (WHERE is_low_result = TRUE) AS low_result_searches,
                    COUNT(*) FILTER (WHERE opened_product = TRUE) AS searches_with_product_view,
                    COUNT(*) FILTER (WHERE contacted_seller = TRUE) AS searches_with_seller_contact,
                    COUNT(*) FILTER (WHERE clicked_result = FALSE) AS abandoned_searches
                FROM analytics_search_log
                WHERE {where_sql}
            """),
            params,
        ).mappings().first()

        top_queries = db.execute(
            text(f"""
                SELECT
                    query_normalized AS query,
                    COUNT(*) AS search_count,
                    ROUND(CAST(AVG(results_count) AS NUMERIC), 1) AS avg_results,
                    COUNT(*) FILTER (WHERE opened_product = TRUE) AS product_views,
                    COUNT(*) FILTER (WHERE contacted_seller = TRUE) AS seller_contacts
                FROM analytics_search_log
                WHERE {where_sql}
                GROUP BY query_normalized
                ORDER BY search_count DESC
                LIMIT :limit
            """),
            params,
        ).mappings().all()

        zero_result_report = db.execute(
            text(f"""
                SELECT
                    query_normalized AS query,
                    COUNT(*) AS missed_searches,
                    COUNT(DISTINCT anonymous_id) AS unique_visitors,
                    MAX(country) AS top_country,
                    MAX(selected_category) AS category
                FROM analytics_search_log
                WHERE {where_sql} AND is_zero_result = TRUE
                GROUP BY query_normalized
                ORDER BY missed_searches DESC
                LIMIT :limit
            """),
            params,
        ).mappings().all()

        by_location = db.execute(
            text(f"""
                SELECT
                    country,
                    COALESCE(city, 'Unknown') AS city,
                    COUNT(*) AS searches,
                    COUNT(*) FILTER (WHERE is_zero_result = TRUE) AS zero_results
                FROM analytics_search_log
                WHERE {where_sql}
                GROUP BY country, COALESCE(city, 'Unknown')
                ORDER BY searches DESC
                LIMIT 25
            """),
            params,
        ).mappings().all()

        return {
            "window_hours": hours,
            "summary": dict(summary) if summary else {},
            "top_searches": [dict(r) for r in top_queries],
            "zero_result_inventory_gaps": [dict(r) for r in zero_result_report],
            "demand_by_location": [dict(r) for r in by_location],
        }

    def get_funnel(self, db: Session, hours: int = 168, platform: Optional[str] = None) -> Dict[str, Any]:
        since = _cutoff(hours)
        plat_sql = "AND platform = :platform" if platform else ""
        params: Dict[str, Any] = {"since": since}
        if platform:
            params["platform"] = platform

        counts_rows = db.execute(
            text(f"""
                SELECT
                    event_name,
                    COUNT(*) AS event_count,
                    COUNT(DISTINCT session_id) AS unique_sessions,
                    COUNT(DISTINCT anonymous_id) AS unique_visitors
                FROM visitor_analytics_event
                WHERE occurred_at >= :since AND is_test = FALSE {plat_sql}
                GROUP BY event_name
            """),
            params,
        ).mappings().all()
        by_name = {r["event_name"]: dict(r) for r in counts_rows}

        def build_steps(step_names: List[str]) -> List[Dict[str, Any]]:
            steps = []
            prev_sessions: Optional[int] = None
            for name in step_names:
                cur = int(by_name.get(name, {}).get("unique_sessions", 0))
                conv = round((cur / prev_sessions) * 100, 1) if prev_sessions and prev_sessions > 0 else (100.0 if cur > 0 else 0.0)
                drop = round(100.0 - conv, 1) if prev_sessions and prev_sessions > 0 else 0.0
                steps.append({
                    "stage": name,
                    "sessions": cur,
                    "events": int(by_name.get(name, {}).get("event_count", 0)),
                    "visitors": int(by_name.get(name, {}).get("unique_visitors", 0)),
                    "step_conversion_pct": conv,
                    "abandonment_pct": drop,
                })
                prev_sessions = cur
            return steps

        return {
            "window_hours": hours,
            "visitor_journey": build_steps([
                "session_start",
                "page_view",
                "view_category",
                "search",
                "view_item",
                "favorite_item",
                "contact_seller",
                "sign_up_started",
                "sign_up_completed",
                "login",
            ]),
            "registration_journey": build_steps([
                "sign_up_started",
                "account_type_selected",
                "registration_details_submitted",
                "verification_started",
                "verification_delivered",
                "verification_completed",
                "profile_completed",
                "dashboard_reached",
                "sign_up_completed",
            ]),
            "verification_failures": int(by_name.get("verification_failed", {}).get("event_count", 0)),
            "seller_journey": build_steps([
                "seller_registration_started",
                "seller_registration_completed",
                "shop_created",
                "listing_created",
                "listing_image_uploaded",
                "listing_published",
                "listing_viewed",
                "contact_seller",
            ]),
        }

    def get_products(self, db: Session, hours: int = 168, limit: int = 25) -> Dict[str, Any]:
        since = _cutoff(hours)
        params = {"since": since, "limit": min(max(limit, 5), 100)}

        top_products = db.execute(
            text("""
                SELECT
                    e.listing_id,
                    COALESCE(l.title_en, 'Listing #' || CAST(e.listing_id AS TEXT)) AS title,
                    COUNT(*) FILTER (WHERE e.event_name IN ('view_item', 'listing_viewed')) AS views,
                    COUNT(*) FILTER (WHERE e.event_name = 'favorite_item') AS favorites,
                    COUNT(*) FILTER (WHERE e.event_name = 'contact_seller') AS contacts,
                    COUNT(*) FILTER (WHERE e.event_name = 'add_to_cart') AS add_to_carts
                FROM visitor_analytics_event e
                LEFT JOIN listing l ON l.id = e.listing_id
                WHERE e.occurred_at >= :since AND e.is_test = FALSE AND e.listing_id IS NOT NULL
                GROUP BY e.listing_id, l.title_en
                ORDER BY views DESC
                LIMIT :limit
            """),
            params,
        ).mappings().all()

        top_categories = db.execute(
            text("""
                SELECT
                    category_name AS category,
                    COUNT(*) FILTER (WHERE event_name IN ('view_category', 'view_item', 'listing_viewed')) AS views,
                    COUNT(*) FILTER (WHERE event_name = 'contact_seller') AS contacts
                FROM visitor_analytics_event
                WHERE occurred_at >= :since AND is_test = FALSE AND category_name IS NOT NULL
                GROUP BY category_name
                ORDER BY views DESC
                LIMIT :limit
            """),
            params,
        ).mappings().all()

        high_views_low_engagement = db.execute(
            text("""
                SELECT
                    e.listing_id,
                    COALESCE(l.title_en, 'Listing #' || CAST(e.listing_id AS TEXT)) AS title,
                    COUNT(*) FILTER (WHERE e.event_name IN ('view_item', 'listing_viewed')) AS views,
                    COUNT(*) FILTER (WHERE e.event_name IN ('favorite_item', 'contact_seller', 'add_to_cart')) AS engagements
                FROM visitor_analytics_event e
                LEFT JOIN listing l ON l.id = e.listing_id
                WHERE e.occurred_at >= :since AND e.is_test = FALSE AND e.listing_id IS NOT NULL
                GROUP BY e.listing_id, l.title_en
                HAVING COUNT(*) FILTER (WHERE e.event_name IN ('view_item', 'listing_viewed')) >= 5
                   AND COUNT(*) FILTER (WHERE e.event_name IN ('favorite_item', 'contact_seller', 'add_to_cart')) = 0
                ORDER BY views DESC
                LIMIT :limit
            """),
            params,
        ).mappings().all()

        demand_by_location = db.execute(
            text("""
                SELECT
                    country,
                    COALESCE(city, 'Unknown') AS city,
                    COUNT(*) FILTER (WHERE event_name IN ('view_item', 'listing_viewed')) AS product_views,
                    COUNT(*) FILTER (WHERE event_name = 'contact_seller') AS seller_contacts
                FROM visitor_analytics_event
                WHERE occurred_at >= :since AND is_test = FALSE
                GROUP BY country, COALESCE(city, 'Unknown')
                ORDER BY product_views DESC
                LIMIT 25
            """),
            {"since": since},
        ).mappings().all()

        return {
            "window_hours": hours,
            "most_viewed_products": [dict(r) for r in top_products],
            "most_viewed_categories": [dict(r) for r in top_categories],
            "high_views_low_engagement": [dict(r) for r in high_views_low_engagement],
            "demand_by_location": [dict(r) for r in demand_by_location],
        }

    def get_sellers(self, db: Session, hours: int = 168, limit: int = 25) -> Dict[str, Any]:
        since = _cutoff(hours)
        params = {"since": since, "limit": min(max(limit, 5), 100)}

        active_shops = db.execute(
            text("""
                SELECT
                    e.shop_id,
                    COALESCE(u.business_name, u.full_name, 'Shop #' || CAST(e.shop_id AS TEXT)) AS shop_name,
                    COUNT(*) FILTER (WHERE e.event_name IN ('view_item', 'listing_viewed')) AS listing_views,
                    COUNT(*) FILTER (WHERE e.event_name = 'contact_seller') AS seller_enquiries,
                    COUNT(*) FILTER (WHERE e.event_name = 'listing_published') AS listings_published
                FROM visitor_analytics_event e
                LEFT JOIN "user" u ON u.id = e.shop_id
                WHERE e.occurred_at >= :since AND e.is_test = FALSE AND e.shop_id IS NOT NULL
                GROUP BY e.shop_id, u.business_name, u.full_name
                ORDER BY seller_enquiries DESC, listing_views DESC
                LIMIT :limit
            """),
            params,
        ).mappings().all()

        new_listings_trend = db.execute(
            text("""
                SELECT
                    DATE_TRUNC('day', occurred_at) AS day,
                    COUNT(*) AS listings_published
                FROM visitor_analytics_event
                WHERE occurred_at >= :since AND is_test = FALSE AND event_name = 'listing_published'
                GROUP BY DATE_TRUNC('day', occurred_at)
                ORDER BY day ASC
            """),
            {"since": since},
        ).mappings().all()

        activation = db.execute(
            text("""
                WITH reg AS (
                    SELECT user_id, MIN(occurred_at) AS reg_at
                    FROM visitor_analytics_event
                    WHERE is_test = FALSE AND user_id IS NOT NULL
                      AND event_name IN ('sign_up_completed', 'seller_registration_completed')
                    GROUP BY user_id
                ),
                pub AS (
                    SELECT user_id, MIN(occurred_at) AS first_pub_at
                    FROM visitor_analytics_event
                    WHERE is_test = FALSE AND user_id IS NOT NULL AND event_name = 'listing_published'
                    GROUP BY user_id
                )
                SELECT
                    COUNT(reg.user_id) AS registered_users,
                    COUNT(pub.user_id) AS activated_sellers,
                    COALESCE(AVG(EXTRACT(EPOCH FROM (pub.first_pub_at - reg.reg_at))) / 3600.0, 0) AS avg_hours_to_first_listing
                FROM reg
                LEFT JOIN pub ON pub.user_id = reg.user_id AND pub.first_pub_at >= reg.reg_at
                WHERE reg.reg_at >= :since
            """),
            {"since": since},
        ).mappings().first()

        return {
            "window_hours": hours,
            "top_shops_and_sellers": [dict(r) for r in active_shops],
            "new_listings_over_time": [
                {"day": str(r["day"]), "listings_published": int(r["listings_published"])}
                for r in new_listings_trend
            ],
            "seller_activation": dict(activation) if activation else {},
        }

    def get_acquisition(self, db: Session, hours: int = 168) -> Dict[str, Any]:
        since = _cutoff(hours)

        channels = db.execute(
            text("""
                SELECT
                    traffic_channel,
                    COUNT(*) AS sessions,
                    COUNT(DISTINCT anonymous_id) AS visitors,
                    COUNT(*) FILTER (WHERE is_registered = TRUE) AS registered_sessions,
                    COALESCE(AVG(duration_seconds), 0) AS avg_duration_seconds
                FROM analytics_session
                WHERE started_at >= :since AND is_test = FALSE
                GROUP BY traffic_channel
                ORDER BY sessions DESC
            """),
            {"since": since},
        ).mappings().all()

        campaigns = db.execute(
            text("""
                SELECT
                    COALESCE(utm_source, '(none)') AS utm_source,
                    COALESCE(utm_medium, '(none)') AS utm_medium,
                    COALESCE(utm_campaign, '(none)') AS utm_campaign,
                    COUNT(*) AS sessions,
                    COUNT(DISTINCT anonymous_id) AS visitors,
                    COUNT(*) FILTER (WHERE is_registered = TRUE) AS registered_sessions
                FROM analytics_session
                WHERE started_at >= :since AND is_test = FALSE
                  AND (utm_source IS NOT NULL OR utm_campaign IS NOT NULL)
                GROUP BY utm_source, utm_medium, utm_campaign
                ORDER BY sessions DESC
                LIMIT 30
            """),
            {"since": since},
        ).mappings().all()

        referrers = db.execute(
            text("""
                SELECT
                    referrer_host,
                    COUNT(*) AS sessions,
                    COUNT(DISTINCT anonymous_id) AS visitors
                FROM analytics_session
                WHERE started_at >= :since AND is_test = FALSE AND referrer_host IS NOT NULL
                GROUP BY referrer_host
                ORDER BY sessions DESC
                LIMIT 25
            """),
            {"since": since},
        ).mappings().all()

        return {
            "window_hours": hours,
            "by_channel": [dict(r) for r in channels],
            "by_campaign": [dict(r) for r in campaigns],
            "top_referrers": [dict(r) for r in referrers],
        }

    def get_retention(self, db: Session, days: int = 30) -> Dict[str, Any]:
        since = datetime.now(timezone.utc) - timedelta(days=min(max(days, 7), 180))

        split = db.execute(
            text("""
                SELECT
                    DATE_TRUNC('day', started_at) AS day,
                    COUNT(DISTINCT anonymous_id) FILTER (WHERE is_returning = FALSE) AS new_visitors,
                    COUNT(DISTINCT anonymous_id) FILTER (WHERE is_returning = TRUE) AS returning_visitors
                FROM analytics_session
                WHERE started_at >= :since AND is_test = FALSE
                GROUP BY DATE_TRUNC('day', started_at)
                ORDER BY day ASC
            """),
            {"since": since},
        ).mappings().all()

        cohorts = db.execute(
            text("""
                WITH first_seen AS (
                    SELECT anonymous_id, DATE_TRUNC('week', MIN(started_at)) AS cohort_week
                    FROM analytics_session
                    WHERE started_at >= :since AND is_test = FALSE
                    GROUP BY anonymous_id
                ),
                activity AS (
                    SELECT
                        f.cohort_week,
                        FLOOR(EXTRACT(EPOCH FROM (DATE_TRUNC('week', s.started_at) - f.cohort_week)) / 604800)::int AS week_offset,
                        COUNT(DISTINCT s.anonymous_id) AS active_visitors
                    FROM first_seen f
                    JOIN analytics_session s ON s.anonymous_id = f.anonymous_id AND s.is_test = FALSE
                    GROUP BY f.cohort_week, week_offset
                )
                SELECT cohort_week, week_offset, active_visitors
                FROM activity
                WHERE week_offset >= 0 AND week_offset <= 8
                ORDER BY cohort_week DESC, week_offset ASC
            """),
            {"since": since},
        ).mappings().all()

        return {
            "window_days": days,
            "daily_new_vs_returning": [
                {
                    "day": str(r["day"]),
                    "new_visitors": int(r["new_visitors"]),
                    "returning_visitors": int(r["returning_visitors"]),
                }
                for r in split
            ],
            "weekly_cohorts": [
                {
                    "cohort_week": str(r["cohort_week"]),
                    "week_offset": int(r["week_offset"]),
                    "active_visitors": int(r["active_visitors"]),
                }
                for r in cohorts
            ],
        }

    def anonymize_user_records(self, db: Session, user_id: int) -> Dict[str, int]:
        """Privacy/GDPR compliance: unlink user_id from analytics tables upon account deletion."""
        res_sessions = db.execute(
            text("UPDATE analytics_session SET user_id = NULL, is_registered = FALSE WHERE user_id = :uid"),
            {"uid": user_id},
        )
        res_events = db.execute(
            text("UPDATE visitor_analytics_event SET user_id = NULL WHERE user_id = :uid"),
            {"uid": user_id},
        )
        res_searches = db.execute(
            text("UPDATE analytics_search_log SET user_id = NULL WHERE user_id = :uid"),
            {"uid": user_id},
        )
        # Anonymize extended tables as well (best-effort if tables exist)
        otp_anon = 0
        email_anon = 0
        for tbl_name in ("analytics_otp_event", "analytics_email_event"):
            try:
                r = db.execute(text(f"UPDATE {tbl_name} SET user_id = NULL WHERE user_id = :uid"), {"uid": user_id})
                if tbl_name == "analytics_otp_event":
                    otp_anon = r.rowcount or 0
                else:
                    email_anon = r.rowcount or 0
            except Exception:
                pass
        try:
            db.execute(text("DELETE FROM analytics_identity_link WHERE user_id = :uid"), {"uid": user_id})
        except Exception:
            pass
        db.commit()
        return {
            "sessions_anonymized": res_sessions.rowcount or 0,
            "events_anonymized": res_events.rowcount or 0,
            "searches_anonymized": res_searches.rowcount or 0,
            "otp_events_anonymized": otp_anon,
            "email_events_anonymized": email_anon,
        }


analytics_repository = VisitorAnalyticsRepository()
