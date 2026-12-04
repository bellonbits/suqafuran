"""Celery background tasks for Visitor Intelligence daily aggregation, retention, and metrics."""

from datetime import datetime, timedelta, timezone
import logging

from app.core.metrics import ACTIVE_SESSIONS_GAUGE, ACTIVE_VISITORS_GAUGE, CELERY_TASK_FAILURES_TOTAL
from app.modules.analytics.aggregation import aggregate_daily_summary, purge_expired_analytics
from app.modules.analytics.session_manager import session_manager
from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.analytics_tasks.aggregate_daily_visitor_analytics")
def aggregate_daily_visitor_analytics():
    """Roll up today and yesterday's Visitor Intelligence sessions/events into analytics_daily_summary."""
    try:
        today = datetime.now(timezone.utc).date()
        yesterday = today - timedelta(days=1)
        res_today = aggregate_daily_summary(today)
        res_yesterday = aggregate_daily_summary(yesterday)
        return {"today": res_today, "yesterday": res_yesterday}
    except Exception as e:
        CELERY_TASK_FAILURES_TOTAL.labels(task_name="aggregate_daily_visitor_analytics").inc()
        logger.error(f"aggregate_daily_visitor_analytics failed: {e}", exc_info=True)
        raise


@celery_app.task(name="app.tasks.analytics_tasks.cleanup_expired_analytics_data")
def cleanup_expired_analytics_data():
    """Purge raw events (>90d), search logs (>180d), sessions (>180d), and daily summaries (>730d)."""
    try:
        return purge_expired_analytics()
    except Exception as e:
        CELERY_TASK_FAILURES_TOTAL.labels(task_name="cleanup_expired_analytics_data").inc()
        logger.error(f"cleanup_expired_analytics_data failed: {e}", exc_info=True)
        raise


@celery_app.task(name="app.tasks.analytics_tasks.refresh_live_visitor_metrics")
def refresh_live_visitor_metrics():
    """Keep Redis active-session sorted sets pruned and Prometheus gauges updated."""
    try:
        snap = session_manager.get_live_snapshot()
        ACTIVE_SESSIONS_GAUGE.set(snap["active_sessions"])
        for plat, cnt in snap["by_platform"].items():
            ACTIVE_VISITORS_GAUGE.labels(platform=plat).set(cnt)
        return {"active_visitors": snap["active_visitors"], "active_sessions": snap["active_sessions"]}
    except Exception as e:
        CELERY_TASK_FAILURES_TOTAL.labels(task_name="refresh_live_visitor_metrics").inc()
        logger.error(f"refresh_live_visitor_metrics failed: {e}", exc_info=True)
        raise
