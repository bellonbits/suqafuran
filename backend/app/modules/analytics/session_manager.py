"""Redis-backed real-time active session manager, deduplication, and live activity feed."""

from datetime import datetime, timezone
import json
import logging
import os
import time
from typing import Any, Dict, List, Optional, Set

from app.core.config import settings

logger = logging.getLogger(__name__)

# Configurable inactivity window for defining active visitors (default 5 minutes = 300s)
ACTIVE_VISITOR_WINDOW_SECONDS = int(os.getenv("ANALYTICS_ACTIVE_WINDOW_SECONDS", "300"))
SESSION_METADATA_TTL_SECONDS = 1800  # 30 minutes
DEDUP_TTL_SECONDS = 86400  # 24 hours
LIVE_FEED_MAX_ITEMS = 100

KEY_ACTIVE_SESSIONS = "vi:active_sessions"
KEY_ACTIVE_VISITORS = "vi:active_visitors"
KEY_LIVE_FEED = "vi:live_feed"
CHANNEL_LIVE_STREAM = "vi:live_stream"


class VisitorSessionManager:
    """Manages ephemeral real-time visitor state in Redis with graceful fallback."""

    def __init__(self) -> None:
        self.redis = None
        self._local_dedup: Set[str] = set()
        self._local_feed: List[Dict[str, Any]] = []
        self._connect()

    def _connect(self) -> None:
        try:
            from app.utils.redis import from_url_safe
            client = from_url_safe(settings.REDIS_URL, decode_responses=True)
            client.ping()
            self.redis = client
        except Exception as e:
            logger.warning(f"[VisitorIntelligence] Redis unavailable (graceful fallback): {e}")
            self.redis = None

    def _ensure_redis(self):
        if self.redis is not None:
            try:
                self.redis.ping()
                return self.redis
            except Exception:
                self.redis = None
        self._connect()
        return self.redis

    def is_duplicate_event(self, event_id: str) -> bool:
        """Idempotency gate: returns True if event_id was already seen."""
        r = self._ensure_redis()
        if r is not None:
            try:
                was_set = r.set(f"vi:dedup:{event_id}", "1", nx=True, ex=DEDUP_TTL_SECONDS)
                return not bool(was_set)
            except Exception as e:
                logger.debug(f"[VisitorIntelligence] Redis dedup error: {e}")

        # In-memory fallback (bounded)
        if event_id in self._local_dedup:
            return True
        if len(self._local_dedup) > 10000:
            self._local_dedup.clear()
        self._local_dedup.add(event_id)
        return False

    def touch_session(
        self,
        *,
        session_id: str,
        anonymous_id: str,
        platform: str,
        country: str,
        city: Optional[str],
        device_type: str,
        is_returning: bool,
        is_registered: bool,
        page_url: Optional[str],
        traffic_channel: str,
    ) -> None:
        """Record active session heartbeat in Redis sorted sets (5-minute active window)."""
        r = self._ensure_redis()
        if r is None:
            return
        now = time.time()
        cutoff = now - ACTIVE_VISITOR_WINDOW_SECONDS
        try:
            pipe = r.pipeline(transaction=False)
            pipe.zadd(KEY_ACTIVE_SESSIONS, {session_id: now})
            pipe.zadd(KEY_ACTIVE_VISITORS, {anonymous_id: now})
            pipe.zremrangebyscore(KEY_ACTIVE_SESSIONS, "-inf", cutoff)
            pipe.zremrangebyscore(KEY_ACTIVE_VISITORS, "-inf", cutoff)
            pipe.hset(
                f"vi:session:{session_id}",
                mapping={
                    "anonymous_id": anonymous_id,
                    "platform": platform,
                    "country": country or "Unknown",
                    "city": city or "",
                    "device_type": device_type or "unknown",
                    "is_returning": "1" if is_returning else "0",
                    "is_registered": "1" if is_registered else "0",
                    "last_page": page_url or "/",
                    "traffic_channel": traffic_channel or "direct",
                    "last_seen": str(int(now)),
                },
            )
            pipe.expire(f"vi:session:{session_id}", SESSION_METADATA_TTL_SECONDS)
            pipe.execute()
        except Exception as e:
            logger.debug(f"[VisitorIntelligence] Redis touch_session error: {e}")

    def end_session(self, session_id: str) -> None:
        r = self._ensure_redis()
        if r is None:
            return
        try:
            r.zrem(KEY_ACTIVE_SESSIONS, session_id)
            r.delete(f"vi:session:{session_id}")
        except Exception:
            pass

    def push_live_activity(self, feed_item: Dict[str, Any]) -> None:
        """Push an anonymized, zero-PII event to the live admin feed & pub/sub stream."""
        payload = json.dumps(feed_item, default=str)
        r = self._ensure_redis()
        if r is not None:
            try:
                pipe = r.pipeline(transaction=False)
                pipe.lpush(KEY_LIVE_FEED, payload)
                pipe.ltrim(KEY_LIVE_FEED, 0, LIVE_FEED_MAX_ITEMS - 1)
                pipe.publish(CHANNEL_LIVE_STREAM, payload)
                pipe.execute()
                return
            except Exception as e:
                logger.debug(f"[VisitorIntelligence] Redis push_live_activity error: {e}")

        self._local_feed.insert(0, feed_item)
        if len(self._local_feed) > LIVE_FEED_MAX_ITEMS:
            self._local_feed = self._local_feed[:LIVE_FEED_MAX_ITEMS]

    def get_live_snapshot(self, window_seconds: int = ACTIVE_VISITOR_WINDOW_SECONDS) -> Dict[str, Any]:
        """Return real-time active visitor & session snapshot from Redis."""
        now = time.time()
        cutoff = now - window_seconds
        r = self._ensure_redis()

        if r is None:
            return {
                "active_visitors": 0,
                "active_sessions": 0,
                "window_seconds": window_seconds,
                "by_platform": {"web": 0, "android": 0, "ios": 0},
                "by_country": {},
                "new_visitors": 0,
                "returning_visitors": 0,
                "registered_visitors": 0,
                "anonymous_visitors": 0,
                "live_feed": self._local_feed[:30],
                "redis_connected": False,
                "generated_at": datetime.now(timezone.utc).isoformat(),
            }

        try:
            r.zremrangebyscore(KEY_ACTIVE_SESSIONS, "-inf", cutoff)
            r.zremrangebyscore(KEY_ACTIVE_VISITORS, "-inf", cutoff)

            session_ids = r.zrangebyscore(KEY_ACTIVE_SESSIONS, cutoff, "+inf")
            active_visitors = int(r.zcount(KEY_ACTIVE_VISITORS, cutoff, "+inf"))

            by_platform = {"web": 0, "android": 0, "ios": 0}
            by_country: Dict[str, int] = {}
            new_count = 0
            returning_count = 0
            registered_count = 0
            anonymous_count = 0

            if session_ids:
                pipe = r.pipeline(transaction=False)
                for sid in session_ids[:500]:
                    pipe.hgetall(f"vi:session:{sid}")
                metas = pipe.execute()

                for meta in metas:
                    if not meta:
                        continue
                    plat = meta.get("platform", "web")
                    by_platform[plat] = by_platform.get(plat, 0) + 1
                    country = meta.get("country", "Unknown") or "Unknown"
                    by_country[country] = by_country.get(country, 0) + 1
                    if meta.get("is_returning") == "1":
                        returning_count += 1
                    else:
                        new_count += 1
                    if meta.get("is_registered") == "1":
                        registered_count += 1
                    else:
                        anonymous_count += 1

            raw_feed = r.lrange(KEY_LIVE_FEED, 0, 49)
            live_feed = []
            for entry in raw_feed:
                try:
                    live_feed.append(json.loads(entry))
                except Exception:
                    pass

            return {
                "active_visitors": active_visitors,
                "active_sessions": len(session_ids),
                "window_seconds": window_seconds,
                "by_platform": by_platform,
                "by_country": dict(sorted(by_country.items(), key=lambda x: x[1], reverse=True)[:20]),
                "new_visitors": new_count,
                "returning_visitors": returning_count,
                "registered_visitors": registered_count,
                "anonymous_visitors": anonymous_count,
                "live_feed": live_feed,
                "redis_connected": True,
                "generated_at": datetime.now(timezone.utc).isoformat(),
            }
        except Exception as e:
            logger.warning(f"[VisitorIntelligence] get_live_snapshot error: {e}")
            return {
                "active_visitors": 0,
                "active_sessions": 0,
                "window_seconds": window_seconds,
                "by_platform": {"web": 0, "android": 0, "ios": 0},
                "by_country": {},
                "new_visitors": 0,
                "returning_visitors": 0,
                "registered_visitors": 0,
                "anonymous_visitors": 0,
                "live_feed": [],
                "redis_connected": False,
                "generated_at": datetime.now(timezone.utc).isoformat(),
            }


session_manager = VisitorSessionManager()
