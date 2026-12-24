"""External observability collectors for Cloudflare Analytics/WAF and Google Analytics 4.

Both collectors are strictly opt-in via environment variables and fail safely
when credentials are not configured.
"""

from datetime import datetime, timedelta
import json
import logging
import os
import urllib.request
from typing import Dict, Any

from app.core.metrics import (
    CLOUDFLARE_REQUESTS_TOTAL,
    CLOUDFLARE_THREATS_TOTAL,
    CLOUDFLARE_BANDWIDTH_BYTES,
    GA4_METRICS_GAUGE,
    CELERY_QUEUE_SIZE,
)

logger = logging.getLogger(__name__)


def collect_cloudflare_metrics() -> Dict[str, Any]:
    """Fetch last-24h Cloudflare zone requests, threats, and bandwidth via GraphQL API."""
    token = (os.getenv("CLOUDFLARE_API_TOKEN") or "").strip()
    zone_id = (os.getenv("CLOUDFLARE_ZONE_ID") or "").strip()
    if not token or not zone_id:
        return {"configured": False}

    since = (datetime.utcnow() - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    until = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    query = """
    query($zoneTag: string, $since: Time, $until: Time) {
      viewer {
        zones(filter: {zoneTag: $zoneTag}) {
          httpRequests1dGroups(limit: 1, filter: {datetime_geq: $since, datetime_leq: $until}) {
            sum {
              requests
              cachedRequests
              threats
              bytes
            }
          }
        }
      }
    }
    """
    payload = json.dumps({
        "query": query,
        "variables": {"zoneTag": zone_id, "since": since, "until": until},
    }).encode("utf-8")

    try:
        req = urllib.request.Request(
            "https://api.cloudflare.com/client/v4/graphql",
            data=payload,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        groups = (
            data.get("data", {})
            .get("viewer", {})
            .get("zones", [{}])[0]
            .get("httpRequests1dGroups", [])
        )
        if groups:
            s = groups[0].get("sum", {})
            total_reqs = float(s.get("requests", 0) or 0)
            cached_reqs = float(s.get("cachedRequests", 0) or 0)
            uncached_reqs = max(0.0, total_reqs - cached_reqs)
            threats = float(s.get("threats", 0) or 0)
            bw = float(s.get("bytes", 0) or 0)

            CLOUDFLARE_REQUESTS_TOTAL.labels(cache_status="cached").set(cached_reqs)
            CLOUDFLARE_REQUESTS_TOTAL.labels(cache_status="uncached").set(uncached_reqs)
            CLOUDFLARE_THREATS_TOTAL.set(threats)
            CLOUDFLARE_BANDWIDTH_BYTES.set(bw)
            return {"configured": True, "requests": total_reqs, "threats": threats, "bytes": bw}
    except Exception as exc:
        logger.warning("Cloudflare metrics collection failed: %s", exc)
        return {"configured": True, "error": str(exc)}
    return {"configured": True, "requests": 0}


def collect_ga4_metrics() -> Dict[str, Any]:
    """Fetch last-24h website metrics from Google Analytics 4 Data API when configured."""
    property_id = (os.getenv("GA4_PROPERTY_ID") or "").strip()
    creds_path = (os.getenv("GOOGLE_APPLICATION_CREDENTIALS") or "").strip()
    if not property_id or not creds_path:
        return {"configured": False}

    try:
        from google.analytics.data_v1beta import BetaAnalyticsDataClient
        from google.analytics.data_v1beta.types import DateRange, Metric, RunReportRequest

        client = BetaAnalyticsDataClient()
        req = RunReportRequest(
            property=f"properties/{property_id}",
            date_ranges=[DateRange(start_date="1daysAgo", end_date="today")],
            metrics=[
                Metric(name="activeUsers"),
                Metric(name="sessions"),
                Metric(name="screenPageViews"),
            ],
        )
        resp = client.run_report(req)
        if resp.rows:
            vals = resp.rows[0].metric_values
            active_users = float(vals[0].value or 0)
            sessions = float(vals[1].value or 0)
            page_views = float(vals[2].value or 0)
            GA4_METRICS_GAUGE.labels(metric="active_users").set(active_users)
            GA4_METRICS_GAUGE.labels(metric="sessions").set(sessions)
            GA4_METRICS_GAUGE.labels(metric="page_views").set(page_views)
            return {"configured": True, "active_users": active_users, "sessions": sessions, "page_views": page_views}
    except ImportError:
        return {"configured": True, "error": "google-analytics-data package not installed"}
    except Exception as exc:
        logger.warning("GA4 metrics collection failed: %s", exc)
        return {"configured": True, "error": str(exc)}
    return {"configured": True}


def refresh_celery_queue_metrics() -> None:
    """Measure Redis-backed Celery queue depths safely."""
    try:
        import redis
        from app.core.config import settings
        r = redis.from_url(settings.REDIS_URL, socket_timeout=1)
        for q in ("celery", "default", "email", "notifications"):
            CELERY_QUEUE_SIZE.labels(queue=q).set(float(r.llen(q) or 0))
    except Exception:
        pass
