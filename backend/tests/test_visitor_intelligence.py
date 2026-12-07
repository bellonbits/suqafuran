"""Comprehensive test suite for Suqafuran Real-Time Visitor Intelligence & Grafana Monitoring.

Uses standard-library ``unittest`` (also compatible with ``pytest``), an isolated in-memory
SQLite database, and an in-memory FakeRedis implementation so tests never touch production
PostgreSQL or Redis instances.
"""

from datetime import datetime, timedelta, timezone
import glob
import json
from pathlib import Path
import time
from types import SimpleNamespace
from typing import Any, Dict, List, Optional
import unittest
from unittest.mock import patch
import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, Session, select
import yaml

from app.api import deps
from app.models.audit import AuditLog
from app.models.listing import Listing
from app.models.user import User
from app.modules.analytics import communications as vi_comms
from app.modules.analytics import event_processor
from app.modules.analytics.geoip import (
    GeoInfo,
    classify_traffic_channel,
    extract_geo_from_request,
    is_trusted_cloudflare_request,
    parse_user_agent,
)
from app.modules.analytics.identity import link_anonymous_session_to_user
from app.modules.analytics.models import (
    AnalyticsCriticalAlertLog,
    AnalyticsDailySummary,
    AnalyticsEmailEvent,
    AnalyticsEvent,
    AnalyticsIdentityLink,
    AnalyticsMessageEvent,
    AnalyticsOtpEvent,
    AnalyticsReportHistory,
    AnalyticsReportSchedule,
    AnalyticsSearchLog,
    AnalyticsSession,
)
from app.modules.analytics.repository import analytics_repository
from app.modules.analytics.router import router as analytics_router
from app.modules.analytics.schemas import ALLOWED_EVENT_NAMES, AnalyticsBatchIn, AnalyticsEventIn
from app.modules.analytics.session_manager import (
    KEY_ACTIVE_SESSIONS,
    KEY_ACTIVE_VISITORS,
    VisitorSessionManager,
    session_manager,
)


# ─── In-Memory FakeRedis (supports sorted sets, hashes, lists, SET NX, pipeline) ───

class _FakePipeline:
    def __init__(self, r: "FakeRedis") -> None:
        self._r = r
        self._ops: List[Any] = []

    def __getattr__(self, name: str):
        def _record(*args, **kwargs):
            self._ops.append((name, args, kwargs))
            return self
        return _record

    def execute(self) -> List[Any]:
        results = []
        for name, args, kwargs in self._ops:
            fn = getattr(self._r, name)
            results.append(fn(*args, **kwargs))
        self._ops.clear()
        return results


class FakeRedis:
    def __init__(self) -> None:
        self.kv: Dict[str, str] = {}
        self.zsets: Dict[str, Dict[str, float]] = {}
        self.hashes: Dict[str, Dict[str, str]] = {}
        self.lists: Dict[str, List[str]] = {}
        self.published: List[tuple] = []

    def ping(self) -> bool:
        return True

    def pipeline(self, transaction: bool = False) -> _FakePipeline:
        return _FakePipeline(self)

    def set(self, key: str, value: str, nx: bool = False, ex: Optional[int] = None) -> bool:
        if nx and key in self.kv:
            return False
        self.kv[key] = value
        return True

    def zadd(self, key: str, mapping: Dict[str, float]) -> int:
        z = self.zsets.setdefault(key, {})
        for member, score in mapping.items():
            z[member] = float(score)
        return len(mapping)

    def zrem(self, key: str, *members: str) -> int:
        z = self.zsets.get(key, {})
        removed = 0
        for m in members:
            if m in z:
                del z[m]
                removed += 1
        return removed

    def zremrangebyscore(self, key: str, min_score: Any, max_score: Any) -> int:
        z = self.zsets.get(key, {})
        low = float("-inf") if min_score == "-inf" else float(min_score)
        high = float("inf") if max_score == "+inf" else float(max_score)
        to_del = [m for m, s in z.items() if low <= s <= high]
        for m in to_del:
            del z[m]
        return len(to_del)

    def zrangebyscore(self, key: str, min_score: Any, max_score: Any) -> List[str]:
        z = self.zsets.get(key, {})
        low = float("-inf") if min_score == "-inf" else float(min_score)
        high = float("inf") if max_score == "+inf" else float(max_score)
        items = [(m, s) for m, s in z.items() if low <= s <= high]
        items.sort(key=lambda x: x[1])
        return [m for m, _ in items]

    def zcount(self, key: str, min_score: Any, max_score: Any) -> int:
        return len(self.zrangebyscore(key, min_score, max_score))

    def hset(self, key: str, mapping: Dict[str, str]) -> int:
        h = self.hashes.setdefault(key, {})
        h.update({k: str(v) for k, v in mapping.items()})
        return len(mapping)

    def hgetall(self, key: str) -> Dict[str, str]:
        return dict(self.hashes.get(key, {}))

    def expire(self, key: str, seconds: int) -> bool:
        return True

    def delete(self, key: str) -> int:
        removed = 0
        for store in (self.kv, self.zsets, self.hashes, self.lists):
            if key in store:
                del store[key]
                removed += 1
        return removed

    def lpush(self, key: str, value: str) -> int:
        lst = self.lists.setdefault(key, [])
        lst.insert(0, value)
        return len(lst)

    def ltrim(self, key: str, start: int, stop: int) -> bool:
        lst = self.lists.get(key, [])
        self.lists[key] = lst[start : stop + 1]
        return True

    def lrange(self, key: str, start: int, stop: int) -> List[str]:
        lst = self.lists.get(key, [])
        return lst[start : stop + 1]

    def publish(self, channel: str, message: str) -> int:
        self.published.append((channel, message))
        return 1


class _IsolatedAnalyticsTestCase(unittest.TestCase):
    """Base test case providing an isolated in-memory SQLite DB + FakeRedis."""

    def setUp(self) -> None:
        self.test_engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        SQLModel.metadata.create_all(
            self.test_engine,
            tables=[
                User.__table__,
                AuditLog.__table__,
                Listing.__table__,
                AnalyticsSession.__table__,
                AnalyticsEvent.__table__,
                AnalyticsSearchLog.__table__,
                AnalyticsDailySummary.__table__,
                AnalyticsIdentityLink.__table__,
                AnalyticsOtpEvent.__table__,
                AnalyticsEmailEvent.__table__,
                AnalyticsMessageEvent.__table__,
                AnalyticsReportSchedule.__table__,
                AnalyticsReportHistory.__table__,
                AnalyticsCriticalAlertLog.__table__,
            ],
        )
        self.fake_redis = FakeRedis()
        self._patchers = [
            patch.object(event_processor, "engine", self.test_engine),
            patch.object(vi_comms, "engine", self.test_engine),
            patch.object(session_manager, "redis", self.fake_redis),
            patch.object(session_manager, "_local_dedup", set()),
            patch.object(session_manager, "_local_feed", []),
            patch.object(session_manager, "_connect", lambda: None),
        ]
        for p in self._patchers:
            p.start()

    def tearDown(self) -> None:
        for p in reversed(self._patchers):
            p.stop()
        self.test_engine.dispose()


def _make_fake_request(
    headers: Optional[Dict[str, str]] = None,
    client_host: str = "172.18.0.1",
) -> Any:
    lower_headers = {k.lower(): v for k, v in (headers or {}).items()}
    return SimpleNamespace(
        headers=lower_headers,
        client=SimpleNamespace(host=client_host),
    )


def _build_test_app(test_engine, current_user_override=None, optional_user_override=None):
    app = FastAPI()
    app.state.limiter = deps.limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.include_router(analytics_router, prefix="/api/v1/analytics")

    def override_get_db():
        with Session(test_engine) as session:
            yield session

    app.dependency_overrides[deps.get_db] = override_get_db
    if current_user_override is not None:
        app.dependency_overrides[deps.get_current_user] = current_user_override
    if optional_user_override is not None:
        app.dependency_overrides[deps.get_current_user_optional] = optional_user_override
    return app


# ─── 1. Schema Validation & Privacy/PII Scrubbing Tests ─────────────────────

class TestSchemaValidationAndPrivacy(unittest.TestCase):
    def test_all_standardized_event_names_accepted(self):
        for event_name in ALLOWED_EVENT_NAMES:
            ev = AnalyticsEventIn(
                event_id=str(uuid.uuid4()),
                event_name=event_name,
                session_id="sess_abc12345",
                anonymous_id="anon_xyz98765",
                platform="web",
            )
            self.assertEqual(ev.event_name, event_name)

    def test_invalid_event_name_rejected(self):
        with self.assertRaises(ValueError):
            AnalyticsEventIn(
                event_id=str(uuid.uuid4()),
                event_name="drop_table_users",
                session_id="sess_abc12345",
                anonymous_id="anon_xyz98765",
            )

    def test_invalid_event_id_and_session_id_rejected(self):
        with self.assertRaises(ValueError):
            AnalyticsEventIn(
                event_id="bad id with spaces; --",
                event_name="page_view",
                session_id="sess_abc12345",
                anonymous_id="anon_xyz98765",
            )
        with self.assertRaises(ValueError):
            AnalyticsEventIn(
                event_id=str(uuid.uuid4()),
                event_name="page_view",
                session_id="bad;sql",
                anonymous_id="anon_xyz98765",
            )

    def test_pii_keys_and_values_scrubbed_recursively(self):
        ev = AnalyticsEventIn(
            event_id=str(uuid.uuid4()),
            event_name="sign_up_started",
            session_id="sess_privacy01",
            anonymous_id="anon_privacy01",
            page_url="/signup?utm_source=google&token=supersecret&email=alice@example.com&otp=123456",
            event_properties={
                "method": "phone",
                "password": "MySecretPassword1!",
                "otp_code": "987654",
                "email": "alice@example.com",
                "phone_number": "+254712345678",
                "chat_text": "Hello meet me at Westgate",
                "freeform_note": "Contact alice@example.com or +254712345678",
                "nested": {
                    "authorization": "Bearer abc",
                    "safe_label": "buyer",
                    "inline_phone": "+254700111222",
                    "contact_note": "+254700111222",
                },
            },
        )

        self.assertEqual(ev.page_url, "/signup?utm_source=google")

        props = ev.event_properties
        self.assertEqual(props["method"], "phone")
        for forbidden in ("password", "otp_code", "email", "phone_number", "chat_text"):
            self.assertNotIn(forbidden, props)
        self.assertNotIn("authorization", props["nested"])
        self.assertNotIn("inline_phone", props["nested"])
        self.assertEqual(props["nested"]["safe_label"], "buyer")
        self.assertIn("[redacted_email]", props["freeform_note"])
        self.assertNotIn("alice@example.com", props["freeform_note"])
        self.assertEqual(props["nested"]["contact_note"], "[redacted_phone]")

    def test_batch_size_cap_enforced(self):
        events = [
            {
                "event_id": str(uuid.uuid4()),
                "event_name": "page_view",
                "session_id": "sess_cap12345",
                "anonymous_id": "anon_cap12345",
            }
            for _ in range(51)
        ]
        with self.assertRaises(ValueError):
            AnalyticsBatchIn(events=events)


# ─── 2. Trusted GeoIP, User-Agent & Traffic Channel Tests ────────────────────

class TestGeoAndUserAgentEnrichment(unittest.TestCase):
    def test_trusted_cloudflare_headers_from_private_proxy(self):
        req = _make_fake_request(
            headers={
                "cf-ray": "8f1234567890abcd-NBO",
                "cf-connecting-ip": "41.90.45.12",
                "cf-ipcountry": "KE",
                "cf-region": "Nairobi",
                "cf-ipcity": "Nairobi",
                "cf-iplatitude": "-1.286389",
                "cf-iplongitude": "36.817223",
            },
            client_host="172.18.0.2",
        )
        self.assertTrue(is_trusted_cloudflare_request(req))
        geo = extract_geo_from_request(req)
        self.assertEqual(geo.trusted_source, "cloudflare")
        self.assertEqual(geo.country, "Kenya")
        self.assertEqual(geo.country_code, "KE")
        self.assertEqual(geo.city, "Nairobi")
        self.assertEqual(geo.latitude, -1.29)
        self.assertEqual(geo.longitude, 36.82)

    def test_cloudflare_headers_trusted_behind_uvicorn_proxy_headers(self):
        req = _make_fake_request(
            headers={
                "cf-ray": "8f1234567890abcd-NBO",
                "cf-connecting-ip": "41.90.141.159",
                "cf-ipcountry": "KE",
                "x-forwarded-for": "41.90.141.159",
            },
            client_host="41.90.141.159",
        )
        self.assertTrue(is_trusted_cloudflare_request(req))
        geo = extract_geo_from_request(req)
        self.assertEqual(geo.country, "Kenya")
        self.assertEqual(geo.country_code, "KE")
        self.assertEqual(geo.latitude, -1.29)

    def test_spoofed_cloudflare_headers_from_public_ip_rejected(self):
        req = _make_fake_request(
            headers={
                "cf-ray": "forged-ray",
                "cf-connecting-ip": "1.2.3.4",
                "cf-ipcountry": "US",
                "cf-ipcity": "FakeCity",
            },
            client_host="198.51.100.42",
        )
        self.assertFalse(is_trusted_cloudflare_request(req))
        geo = extract_geo_from_request(req)
        self.assertEqual(geo.trusted_source, "none")
        self.assertEqual(geo.country, "Unknown")
        self.assertEqual(geo.city, "Unknown City")

    def test_user_agent_parsing_and_bot_detection(self):
        self.assertEqual(
            parse_user_agent(
                "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Mobile Chrome/126.0.0.0 Safari/537.36"
            ),
            ("mobile", "Android", "Chrome", False),
        )
        self.assertEqual(
            parse_user_agent(
                "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 Safari/604.1"
            ),
            ("mobile", "iOS", "Safari", False),
        )
        self.assertTrue(parse_user_agent("Googlebot/2.1 (+http://www.google.com/bot.html)")[3])

    def test_traffic_channel_classification(self):
        self.assertEqual(classify_traffic_channel("google", "cpc", None)[0], "paid")
        self.assertEqual(classify_traffic_channel("tiktok", "social", None)[0], "social")
        self.assertEqual(
            classify_traffic_channel(None, None, "https://www.google.com/search?q=suqafuran"),
            ("organic_search", "www.google.com"),
        )
        self.assertEqual(
            classify_traffic_channel(None, None, "https://m.facebook.com/post/123"),
            ("social", "m.facebook.com"),
        )
        self.assertEqual(
            classify_traffic_channel(None, None, "https://partner-blog.co.ke/review"),
            ("referral", "partner-blog.co.ke"),
        )
        self.assertEqual(
            classify_traffic_channel(None, None, "https://suqafuran.com/listings"),
            ("direct", None),
        )


# ─── 3. Redis Live Session Manager & Active Window Tests ─────────────────────

class TestSessionManager(_IsolatedAnalyticsTestCase):
    def test_active_window_and_deduplication(self):
        eid = str(uuid.uuid4())
        self.assertFalse(session_manager.is_duplicate_event(eid))
        self.assertTrue(session_manager.is_duplicate_event(eid))

        session_manager.touch_session(
            session_id="sess_web_1",
            anonymous_id="anon_1",
            platform="web",
            country="Kenya",
            city="Nairobi",
            device_type="mobile",
            is_returning=False,
            is_registered=False,
            page_url="/listings",
            traffic_channel="organic_search",
        )
        session_manager.touch_session(
            session_id="sess_and_2",
            anonymous_id="anon_2",
            platform="android",
            country="Somalia",
            city="Mogadishu",
            device_type="mobile",
            is_returning=True,
            is_registered=True,
            page_url="/product/42",
            traffic_channel="direct",
        )

        # Inject a stale session older than 5-minute active window (400s ago)
        self.fake_redis.zadd(KEY_ACTIVE_SESSIONS, {"sess_expired": time.time() - 400})
        self.fake_redis.zadd(KEY_ACTIVE_VISITORS, {"anon_expired": time.time() - 400})

        snap = session_manager.get_live_snapshot(window_seconds=300)
        self.assertTrue(snap["redis_connected"])
        self.assertEqual(snap["active_sessions"], 2)
        self.assertEqual(snap["active_visitors"], 2)
        self.assertEqual(snap["by_platform"], {"web": 1, "android": 1, "ios": 0})
        self.assertEqual(snap["by_country"]["Kenya"], 1)
        self.assertEqual(snap["by_country"]["Somalia"], 1)
        self.assertEqual(snap["new_visitors"], 1)
        self.assertEqual(snap["returning_visitors"], 1)
        self.assertEqual(snap["registered_visitors"], 1)
        self.assertEqual(snap["anonymous_visitors"], 1)

        session_manager.end_session("sess_web_1")
        snap2 = session_manager.get_live_snapshot(window_seconds=300)
        self.assertEqual(snap2["active_sessions"], 1)

    def test_graceful_degradation_when_redis_unavailable(self):
        mgr = VisitorSessionManager.__new__(VisitorSessionManager)
        mgr.redis = None
        mgr._local_dedup = set()
        mgr._local_feed = []
        with patch.object(mgr, "_connect", lambda: None):
            self.assertFalse(mgr.is_duplicate_event("ev_local_1"))
            self.assertTrue(mgr.is_duplicate_event("ev_local_1"))
            mgr.push_live_activity({"event_name": "page_view", "country": "Kenya"})
            snap = mgr.get_live_snapshot()
            self.assertFalse(snap["redis_connected"])
            self.assertEqual(len(snap["live_feed"]), 1)


# ─── 4. End-to-End Customer Journey, Search Attribution & Test Isolation ─────

class TestCustomerJourneyPersistenceAndQueries(_IsolatedAnalyticsTestCase):
    def test_full_journey_attribution_and_test_data_exclusion(self):
        now = datetime.now(timezone.utc)
        geo = GeoInfo(
            country="Kenya",
            country_code="KE",
            region="Nairobi",
            city="Nairobi",
            latitude=-1.29,
            longitude=36.82,
            trusted_source="cloudflare",
        )

        session_id = "sess_journey_01"
        anon_id = "anon_journey_01"
        dup_event_id = str(uuid.uuid4())
        journey = [
            AnalyticsEventIn(
                event_id=dup_event_id,
                event_name="session_start",
                session_id=session_id,
                anonymous_id=anon_id,
                platform="web",
                page_url="/",
                utm_source="google",
                utm_medium="organic",
                timestamp=now - timedelta(minutes=5),
            ),
            # Exact duplicate event_id must be ignored
            AnalyticsEventIn(
                event_id=dup_event_id,
                event_name="session_start",
                session_id=session_id,
                anonymous_id=anon_id,
                platform="web",
                page_url="/",
                timestamp=now - timedelta(minutes=5),
            ),
            # Internal admin page must be skipped
            AnalyticsEventIn(
                event_id=str(uuid.uuid4()),
                event_name="page_view",
                session_id=session_id,
                anonymous_id=anon_id,
                platform="web",
                page_url="/admin/monitoring/live",
                timestamp=now - timedelta(minutes=4, seconds=30),
            ),
            AnalyticsEventIn(
                event_id=str(uuid.uuid4()),
                event_name="page_view",
                session_id=session_id,
                anonymous_id=anon_id,
                platform="web",
                page_url="/listings",
                timestamp=now - timedelta(minutes=4),
            ),
            AnalyticsEventIn(
                event_id=str(uuid.uuid4()),
                event_name="search_no_results",
                session_id=session_id,
                anonymous_id=anon_id,
                platform="web",
                page_url="/search",
                event_properties={"query": "Solar Water Heater", "results_count": 0, "category": "Energy"},
                timestamp=now - timedelta(minutes=3),
            ),
            AnalyticsEventIn(
                event_id=str(uuid.uuid4()),
                event_name="search_results",
                session_id=session_id,
                anonymous_id=anon_id,
                platform="web",
                page_url="/search",
                event_properties={"query": "iPhone 15", "results_count": 12, "category": "Electronics"},
                timestamp=now - timedelta(minutes=2),
            ),
            AnalyticsEventIn(
                event_id=str(uuid.uuid4()),
                event_name="view_item",
                session_id=session_id,
                anonymous_id=anon_id,
                platform="web",
                page_url="/product/101",
                event_properties={"listing_id": 101, "shop_id": 55, "category": "Electronics"},
                timestamp=now - timedelta(minutes=1, seconds=30),
            ),
            AnalyticsEventIn(
                event_id=str(uuid.uuid4()),
                event_name="contact_seller",
                session_id=session_id,
                anonymous_id=anon_id,
                platform="web",
                page_url="/product/101",
                event_properties={"listing_id": 101, "shop_id": 55},
                timestamp=now - timedelta(minutes=1),
            ),
            AnalyticsEventIn(
                event_id=str(uuid.uuid4()),
                event_name="sign_up_started",
                session_id=session_id,
                anonymous_id=anon_id,
                platform="web",
                page_url="/signup",
                timestamp=now - timedelta(seconds=45),
            ),
            AnalyticsEventIn(
                event_id=str(uuid.uuid4()),
                event_name="verification_started",
                session_id=session_id,
                anonymous_id=anon_id,
                platform="web",
                page_url="/signup",
                timestamp=now - timedelta(seconds=30),
            ),
            AnalyticsEventIn(
                event_id=str(uuid.uuid4()),
                event_name="verification_completed",
                session_id=session_id,
                anonymous_id=anon_id,
                platform="web",
                page_url="/signup",
                timestamp=now - timedelta(seconds=15),
            ),
            AnalyticsEventIn(
                event_id=str(uuid.uuid4()),
                event_name="sign_up_completed",
                session_id=session_id,
                anonymous_id=anon_id,
                platform="web",
                page_url="/signup",
                timestamp=now,
            ),
            # Synthetic test event (must be excluded from prod queries & live feed)
            AnalyticsEventIn(
                event_id=str(uuid.uuid4()),
                event_name="search_no_results",
                session_id="sess_synth_test",
                anonymous_id="anon_synth_test",
                platform="ios",
                event_properties={"query": "synthetic_probe_term", "results_count": 0},
                is_test=True,
                timestamp=now,
            ),
        ]

        persisted, deduplicated = event_processor.persist_events_batch(
            journey,
            authenticated_user_id=777,
            geo=geo,
            device_type="mobile",
            os_name="Android",
            browser_name="Chrome",
        )
        self.assertEqual(persisted, 11)
        self.assertEqual(deduplicated, 1)

        with Session(self.test_engine) as db:
            sess = db.get(AnalyticsSession, session_id)
            self.assertIsNotNone(sess)
            self.assertEqual(sess.user_id, 777)
            self.assertTrue(sess.is_registered)
            self.assertEqual(sess.page_views, 1)
            self.assertEqual(sess.duration_seconds, 300)
            self.assertEqual(sess.traffic_channel, "organic_search")

            searches = db.exec(
                select(AnalyticsSearchLog).where(AnalyticsSearchLog.is_test == False)  # noqa: E712
            ).all()
            by_q = {s.query_normalized: s for s in searches}
            self.assertTrue(by_q["solar water heater"].is_zero_result)
            self.assertFalse(by_q["solar water heater"].opened_product)

            self.assertFalse(by_q["iphone 15"].is_zero_result)
            self.assertTrue(by_q["iphone 15"].opened_product)
            self.assertTrue(by_q["iphone 15"].contacted_seller)
            self.assertTrue(by_q["iphone 15"].clicked_result)

            overview = analytics_repository.get_overview(db, hours=24)
            self.assertEqual(overview["summary"]["total_sessions"], 1)
            self.assertEqual(overview["summary"]["unique_visitors"], 1)

            search_report = analytics_repository.get_searches(db, hours=24)
            self.assertEqual(search_report["summary"]["total_searches"], 2)
            self.assertEqual(search_report["summary"]["zero_result_searches"], 1)
            self.assertEqual(search_report["summary"]["searches_with_product_view"], 1)
            self.assertEqual(search_report["summary"]["searches_with_seller_contact"], 1)
            gap_queries = [r["query"] for r in search_report["zero_result_inventory_gaps"]]
            self.assertEqual(gap_queries, ["solar water heater"])
            self.assertNotIn("synthetic_probe_term", gap_queries)

            funnel = analytics_repository.get_funnel(db, hours=24)
            reg_stages = {s["stage"]: s for s in funnel["registration_journey"]}
            self.assertEqual(reg_stages["sign_up_started"]["sessions"], 1)
            self.assertEqual(reg_stages["verification_started"]["sessions"], 1)
            self.assertEqual(reg_stages["verification_completed"]["sessions"], 1)
            self.assertEqual(reg_stages["sign_up_completed"]["sessions"], 1)

            # GDPR user anonymization (unlinks both production and test sessions owned by user 777)
            anon_res = analytics_repository.anonymize_user_records(db, user_id=777)
            self.assertEqual(anon_res["sessions_anonymized"], 2)
            self.assertEqual(anon_res["events_anonymized"], 11)
            self.assertEqual(anon_res["searches_anonymized"], 3)
            db.refresh(sess)
            self.assertIsNone(sess.user_id)
            self.assertFalse(sess.is_registered)

        live_snap = session_manager.get_live_snapshot()
        self.assertEqual(live_snap["active_sessions"], 1)
        for item in live_snap["live_feed"]:
            self.assertNotEqual(item["context"].get("query"), "synthetic_probe_term")


# ─── 5. API Integration, RBAC Authorization & Throughput Tests ───────────────

class TestAPIEndpointsAndAuthorization(_IsolatedAnalyticsTestCase):
    def test_public_ingestion_and_bot_filtering(self):
        app = _build_test_app(self.test_engine, optional_user_override=lambda: None)
        client = TestClient(app)

        resp = client.post(
            "/api/v1/analytics/events",
            headers={
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Chrome/126.0.0.0 Safari/537.36",
            },
            json={
                "event_id": str(uuid.uuid4()),
                "event_name": "page_view",
                "session_id": "sess_api_01",
                "anonymous_id": "anon_api_01",
                "platform": "web",
                "page_url": "/categories/electronics",
            },
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["accepted"], 1)
        self.assertEqual(body["ignored_bots"], 0)

        bot_resp = client.post(
            "/api/v1/analytics/events",
            headers={"User-Agent": "AhrefsBot/7.0; +http://ahrefs.com/robot/"},
            json={
                "event_id": str(uuid.uuid4()),
                "event_name": "page_view",
                "session_id": "sess_bot_01",
                "anonymous_id": "anon_bot_01",
                "platform": "web",
            },
        )
        self.assertEqual(bot_resp.status_code, 200)
        self.assertEqual(bot_resp.json()["accepted"], 0)
        self.assertEqual(bot_resp.json()["ignored_bots"], 1)

    def test_admin_endpoints_reject_non_admin_and_allow_admin(self):
        regular_user = SimpleNamespace(id=10, is_active=True, is_admin=False)
        buyer_app = _build_test_app(self.test_engine, current_user_override=lambda: regular_user)
        buyer_client = TestClient(buyer_app)

        protected_paths = [
            "/api/v1/analytics/live",
            "/api/v1/analytics/overview",
            "/api/v1/analytics/geo",
            "/api/v1/analytics/searches",
            "/api/v1/analytics/funnel",
            "/api/v1/analytics/products",
            "/api/v1/analytics/sellers",
            "/api/v1/analytics/acquisition",
            "/api/v1/analytics/retention",
        ]
        for path in protected_paths:
            r = buyer_client.get(path)
            self.assertEqual(r.status_code, 403, f"Expected 403 on {path}, got {r.status_code}")

        self.assertEqual(buyer_client.delete("/api/v1/analytics/privacy/user/10").status_code, 403)

        admin_user = SimpleNamespace(id=1, is_active=True, is_admin=True)
        admin_app = _build_test_app(self.test_engine, current_user_override=lambda: admin_user)
        admin_client = TestClient(admin_app)

        for path in (
            "/api/v1/analytics/live",
            "/api/v1/analytics/overview",
            "/api/v1/analytics/geo",
            "/api/v1/analytics/searches",
            "/api/v1/analytics/funnel",
            "/api/v1/analytics/acquisition",
        ):
            r = admin_client.get(path)
            self.assertEqual(r.status_code, 200, f"Expected 200 on {path}, got {r.status_code}: {r.text}")

    def test_batch_ingestion_throughput_benchmark(self):
        app = _build_test_app(self.test_engine, optional_user_override=lambda: None)
        client = TestClient(app)

        t0 = time.perf_counter()
        for batch_idx in range(2):
            batch = [
                {
                    "event_id": str(uuid.uuid4()),
                    "event_name": "page_view" if i % 2 == 0 else "view_item",
                    "session_id": f"sess_load_{batch_idx}_{i % 5}",
                    "anonymous_id": f"anon_load_{i % 10}",
                    "platform": ("web", "android", "ios")[i % 3],
                    "page_url": f"/product/{1000 + i}",
                    "event_properties": {"listing_id": 1000 + i, "category": "Vehicles"},
                }
                for i in range(50)
            ]
            res = client.post(
                "/api/v1/analytics/batch",
                headers={"User-Agent": "Mozilla/5.0 (Linux; Android 14) Mobile Chrome/125.0"},
                json={"events": batch},
            )
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["accepted"], 50)

        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 5.0, f"Batch ingestion too slow: {elapsed:.2f}s for 100 events")

        with Session(self.test_engine) as db:
            total = db.execute(text("SELECT COUNT(*) FROM visitor_analytics_event")).scalar()
            self.assertEqual(total, 100)


# ─── 6. Grafana Dashboards & Alerting Config Integrity Tests ─────────────────

class TestMonitoringConfigIntegrity(unittest.TestCase):
    REPO_ROOT = Path(__file__).resolve().parents[2]

    def test_twelve_grafana_dashboards_valid_and_safe(self):
        dash_dir = self.REPO_ROOT / "monitoring/grafana/provisioning/dashboards/json"
        mkt_dir = self.REPO_ROOT / "monitoring/grafana/provisioning/dashboards/marketing-dash"
        files = sorted(glob.glob(str(dash_dir / "*.json")))
        mkt_files = sorted(glob.glob(str(mkt_dir / "*.json")))
        self.assertEqual(len(files), 2)
        self.assertEqual(len(mkt_files), 11)
        files = files + mkt_files

        valid_ds_uids = {"prometheus", "postgres", "jaeger"}
        seen_uids = set()
        for fp in files:
            data = json.loads(Path(fp).read_text())
            self.assertNotIn(data["uid"], seen_uids)
            seen_uids.add(data["uid"])
            self.assertTrue(data.get("panels"), f"No panels in {fp}")
            panel_ids = [p.get("id") for p in data["panels"]]
            self.assertEqual(len(panel_ids), len(set(panel_ids)), f"Duplicate panel IDs in {fp}")
            panel_titles = [p.get("title") for p in data["panels"]]
            self.assertEqual(len(panel_titles), len(set(panel_titles)), f"Duplicate panel titles in {fp}")
            for panel in data["panels"]:
                ds = panel.get("datasource")
                if isinstance(ds, dict) and ds.get("uid"):
                    self.assertIn(ds["uid"], valid_ds_uids)
                for target in panel.get("targets", []):
                    expr = target.get("expr", "")
                    self.assertNotIn("\\", expr, f"Backslash escape risk in PromQL ({fp}): {expr}")
                    raw_sql = target.get("rawSql", "")
                    # Never query legacy subscription_features analytics_event table
                    self.assertNotRegex(raw_sql, r"(?<!visitor_)analytics_event\b", f"Legacy table in {fp}")

    def test_prometheus_and_grafana_alert_rules_parse(self):
        prom_alerts = yaml.safe_load((self.REPO_ROOT / "monitoring/prometheus/alerts.yml").read_text())
        self.assertGreaterEqual(len(prom_alerts["groups"]), 2)

        graf_alerts = yaml.safe_load(
            (self.REPO_ROOT / "monitoring/grafana/provisioning/alerting/suqafuran-alerts.yml").read_text()
        )
        self.assertEqual(graf_alerts["apiVersion"], 1)
        total_rules = sum(len(g["rules"]) for g in graf_alerts["groups"])
        self.assertGreaterEqual(total_rules, 10)


class TestServerSideAutoTelemetry(_IsolatedAnalyticsTestCase):
    def test_server_side_capture_populates_views_searches_auth_and_gauges(self):
        from app.core.metrics import ACTIVE_SESSIONS_GAUGE, ACTIVE_VISITORS_GAUGE
        from app.modules.analytics import middleware as vi_mw

        # Execute telemetry synchronously in-test
        with patch.object(vi_mw._TELEMETRY_EXECUTOR, "submit", lambda fn, *a, **kw: fn(*a, **kw)):
            base_headers = {
                "user-agent": "Mozilla/5.0 (Linux; Android 14) Mobile Chrome/126.0",
                "cf-ray": "abc123-NBO",
                "cf-connecting-ip": "41.90.10.22",
                "cf-ipcountry": "KE",
                "cf-ipcity": "Nairobi",
            }

            def _req(method: str, path: str, query: Optional[Dict[str, str]] = None, extra_headers: Optional[Dict[str, str]] = None):
                hdrs = dict(base_headers)
                if extra_headers:
                    hdrs.update(extra_headers)
                return SimpleNamespace(
                    method=method,
                    url=SimpleNamespace(path=path),
                    query_params=query or {},
                    headers=hdrs,
                    client=SimpleNamespace(host="172.18.0.2"),
                )

            # 1. Authenticated member polling messages must be recognized as registered (via JWT_ALGORITHM)
            from jose import jwt as _jose_jwt
            from app.core.config import settings as _settings
            member_token = _jose_jwt.encode({"sub": "88"}, _settings.SECRET_KEY, algorithm=_settings.JWT_ALGORITHM)
            vi_mw.capture_http_telemetry(
                _req("GET", "/api/v1/messages/conversations", extra_headers={"authorization": f"Bearer {member_token}"}),
                200,
            )
            # 2. Legacy/existing anonymous visitor views product, searches with zero results, signs up & verifies OTP
            vi_mw.capture_http_telemetry(_req("GET", "/api/v1/listings/404"), 200)
            vi_mw.record_server_search(_req("GET", "/api/v1/listings/search", {"q": "iPhone 16 Pro"}), query="iPhone 16 Pro", results_count=0)
            vi_mw.capture_http_telemetry(_req("POST", "/api/v1/auth/signup-phone"), 200)
            vi_mw.capture_http_telemetry(_req("POST", "/api/v1/auth/verify-phone-otp"), 200)
            # 2. Updated client (X-VI-Client: 1) browsing must NOT duplicate page_view/view_item
            vi_mw.capture_http_telemetry(_req("GET", "/api/v1/listings/405", extra_headers={"x-vi-client": "1"}), 200)

        with Session(self.test_engine) as db:
            ev_names = [r[0] for r in db.execute(text("SELECT event_name FROM visitor_analytics_event")).all()]
            self.assertIn("view_item", ev_names)
            self.assertIn("search_no_results", ev_names)
            self.assertIn("sign_up_started", ev_names)
            self.assertIn("verification_completed", ev_names)
            self.assertIn("sign_up_completed", ev_names)
            # Listing 405 was skipped because X-VI-Client: 1 was present
            listing_ids = [r[0] for r in db.execute(text("SELECT listing_id FROM visitor_analytics_event WHERE listing_id IS NOT NULL")).all()]
            self.assertEqual(listing_ids, [404])

            # Verify authenticated member from Bearer JWT was recorded as registered (user_id=88)
            reg_users = [r[0] for r in db.execute(text("SELECT user_id FROM analytics_session WHERE is_registered = TRUE")).all()]
            self.assertEqual(reg_users, [88])

            search_rows = db.execute(text("SELECT query_normalized, is_zero_result, country FROM analytics_search_log")).all()
            self.assertEqual(search_rows, [("iphone 16 pro", 1, "Kenya")])

        # 3. Verify /metrics live gauge refresh reads directly from Redis (2 sessions: member 88 + anonymous visitor)
        from app.core.metrics import ACTIVE_ANONYMOUS_VISITORS_GAUGE, ACTIVE_REGISTERED_VISITORS_GAUGE
        vi_mw.refresh_live_gauges_from_redis()
        self.assertEqual(ACTIVE_SESSIONS_GAUGE._value.get(), 2.0)
        self.assertEqual(ACTIVE_VISITORS_GAUGE.labels(platform="web")._value.get(), 2.0)
        self.assertEqual(ACTIVE_REGISTERED_VISITORS_GAUGE._value.get(), 1.0)
        self.assertEqual(ACTIVE_ANONYMOUS_VISITORS_GAUGE._value.get(), 1.0)


# ─── 7. Extended Identity, OTP/Reset, Email/Webhook, Messaging & City Tests ──

class TestExtendedIdentityCommsAndCityIntelligence(_IsolatedAnalyticsTestCase):
    def _seed_users(self, db: Session):
        buyer = User(
            id=101,
            full_name="Amina Hassan",
            email="amina@example.com",
            phone="+254711000101",
            is_active=True,
            is_admin=False,
        )
        seller = User(
            id=202,
            full_name="Kamau Electronics",
            business_name="Kamau Tech Hub",
            email="kamau@example.com",
            phone="+254711000202",
            is_active=True,
            is_admin=False,
        )
        admin = User(
            id=1,
            full_name="Suqafuran Admin",
            email="admin@suqafuran.com",
            is_active=True,
            is_admin=True,
        )
        db.add(buyer)
        db.add(seller)
        db.add(admin)
        db.commit()
        return (
            SimpleNamespace(id=101, full_name="Amina Hassan", is_active=True, is_admin=False),
            SimpleNamespace(id=202, full_name="Kamau Electronics", is_active=True, is_admin=False),
            SimpleNamespace(id=1, full_name="Suqafuran Admin", is_active=True, is_admin=True),
        )

    def test_visitor_identification_and_anonymous_to_registered_linking(self):
        with Session(self.test_engine) as db:
            buyer, _, admin = self._seed_users(db)

        geo_nbo = GeoInfo(
            country="Kenya",
            country_code="KE",
            region="Nairobi",
            city="Nairobi",
            latitude=-1.29,
            longitude=36.82,
            trusted_source="cloudflare",
        )
        # 1. Anonymous visitor browses and searches before logging in
        anon_events = [
            AnalyticsEventIn(
                event_id=str(uuid.uuid4()),
                event_name="page_view",
                session_id="sess_link_01",
                anonymous_id="anon_link_01",
                platform="web",
                page_url="/",
            ),
            AnalyticsEventIn(
                event_id=str(uuid.uuid4()),
                event_name="search_results",
                session_id="sess_link_01",
                anonymous_id="anon_link_01",
                platform="web",
                event_properties={"query": "laptop", "results_count": 5},
            ),
        ]
        event_processor.persist_events_batch(
            anon_events,
            authenticated_user_id=None,
            geo=geo_nbo,
            device_type="desktop",
            os_name="macOS",
            browser_name="Chrome",
        )

        admin_app = _build_test_app(self.test_engine, current_user_override=lambda: admin)
        admin_client = TestClient(admin_app)

        # Before login -> appears as Anonymous Visitor
        r_before = admin_client.get("/api/v1/analytics/visitors/live?visitor_type=anonymous")
        self.assertEqual(r_before.status_code, 200)
        visitors_before = r_before.json()["visitors"]
        self.assertEqual(len(visitors_before), 1)
        self.assertEqual(visitors_before[0]["visitor_name"], "Anonymous Visitor")
        self.assertEqual(visitors_before[0]["city"], "Nairobi")

        # 2. Visitor logs in -> eligible anonymous session linked to Amina Hassan (user_id=101)
        with Session(self.test_engine) as db:
            linked = link_anonymous_session_to_user(
                db, anonymous_id="anon_link_01", session_id="sess_link_01", user_id=101, reason="password_login"
            )
            self.assertEqual(linked, 2)

        # After login -> appears under registered DB full_name with linked searches & page views
        r_after = admin_client.get("/api/v1/analytics/visitors/live?visitor_type=registered&city=Nairobi")
        self.assertEqual(r_after.status_code, 200)
        visitors_after = r_after.json()["visitors"]
        self.assertEqual(len(visitors_after), 1)
        self.assertEqual(visitors_after[0]["visitor_name"], "Amina Hassan")
        self.assertEqual(visitors_after[0]["account_type"], "buyer")
        self.assertEqual(visitors_after[0]["searches_count"], 1)

        # Profile drill-down works and logs an audit entry
        r_prof = admin_client.get("/api/v1/analytics/visitors/101/profile")
        self.assertEqual(r_prof.status_code, 200)
        self.assertEqual(r_prof.json()["account"]["full_name"], "Amina Hassan")
        self.assertEqual(len(r_prof.json()["recent_searches"]), 1)

        with Session(self.test_engine) as db:
            audits = db.execute(text("SELECT action FROM auditlog WHERE action = 'ANALYTICS_IDENTITY_ACCESS'")).all()
            self.assertGreaterEqual(len(audits), 2)

    def test_otp_password_reset_and_resend_webhook_signature_verification(self):
        import base64
        import hashlib
        import hmac

        with Session(self.test_engine) as db:
            buyer, _, admin = self._seed_users(db)

            # 1. OTP lifecycle (registration via Resend)
            vi_comms.record_otp_event(
                "otp_requested", identifier="amina@example.com", purpose="registration",
                channel="email", provider="resend", platform="android", country="Kenya", city="Mombasa", db=db,
            )
            vi_comms.record_otp_event(
                "otp_generated", identifier="amina@example.com", purpose="registration",
                channel="email", provider="resend", delivery_status="generated", platform="android", country="Kenya", city="Mombasa", db=db,
            )
            vi_comms.record_otp_event(
                "otp_dispatch_succeeded", identifier="amina@example.com", purpose="registration",
                channel="email", provider="resend", delivery_status="dispatched",
                provider_message_id="re_msg_otp_001", platform="android", country="Kenya", city="Mombasa", db=db,
            )
            vi_comms.record_otp_event(
                "otp_verification_succeeded", identifier="amina@example.com", purpose="registration",
                channel="email", provider="resend", delivery_status="verified",
                user_id=101, platform="android", country="Kenya", city="Mombasa", db=db,
            )

            # 2. Password reset tracked independently + 3 requests to trigger suspicious flag
            for _ in range(3):
                vi_comms.record_otp_event(
                    "password_reset_requested", identifier="amina@example.com", purpose="password_reset",
                    channel="email", provider="resend", user_id=101, platform="web", country="Kenya", city="Nairobi", db=db,
                )
            vi_comms.record_otp_event(
                "password_reset_failed", identifier="amina@example.com", purpose="password_reset",
                channel="email", provider="resend", delivery_status="failed", failure_category="invalid_code",
                user_id=101, platform="web", country="Kenya", city="Nairobi", db=db,
            )
            vi_comms.record_otp_event(
                "password_reset_completed", identifier="amina@example.com", purpose="password_reset",
                channel="email", provider="resend", delivery_status="verified",
                user_id=101, platform="web", country="Kenya", city="Nairobi", db=db,
            )

            # 3. Marketing campaign outbound record
            vi_comms.record_email_event(
                "accepted", email_scope="marketing", email_category="marketing_campaign",
                provider="resend", user_id=101, recipient_email="amina@example.com",
                provider_message_id="re_msg_camp_001", campaign_id="camp_eid_2026",
                campaign_name="Eid Marketplace Sale", email_subject="Save 20% on Suqafuran",
                country="Kenya", city="Nairobi", db=db,
            )

        admin_app = _build_test_app(self.test_engine, current_user_override=lambda: admin)
        client = TestClient(admin_app)

        # Test Svix HMAC webhook verification
        raw_secret = base64.b64encode(b"super-secret-resend-webhook-key!").decode()
        wh_secret = f"whsec_{raw_secret}"

        def _sign_webhook(svix_id: str, body_dict: Dict[str, Any]):
            ts = str(int(time.time()))
            raw = json.dumps(body_dict).encode("utf-8")
            sig_bytes = hmac.new(
                base64.b64decode(raw_secret),
                f"{svix_id}.{ts}.".encode("utf-8") + raw,
                hashlib.sha256,
            ).digest()
            sig = "v1," + base64.b64encode(sig_bytes).decode("utf-8")
            return raw, {"svix-id": svix_id, "svix-timestamp": ts, "svix-signature": sig, "Content-Type": "application/json"}

        with patch.dict("os.environ", {"RESEND_WEBHOOK_SECRET": wh_secret}):
            # Forged signature rejected with 401
            bad_r = client.post(
                "/api/v1/analytics/webhooks/resend",
                content=b'{"type":"email.delivered","data":{}}',
                headers={"svix-id": "msg_bad", "svix-timestamp": str(int(time.time())), "svix-signature": "v1,invalid"},
            )
            self.assertEqual(bad_r.status_code, 401)

            # Valid delivery webhook for OTP email confirms OTP delivery
            raw_otp, hdr_otp = _sign_webhook(
                "msg_wh_otp_1",
                {"type": "email.delivered", "data": {"email_id": "re_msg_otp_001", "to": ["amina@example.com"]}},
            )
            ok_otp = client.post("/api/v1/analytics/webhooks/resend", content=raw_otp, headers=hdr_otp)
            self.assertEqual(ok_otp.status_code, 200)
            self.assertEqual(ok_otp.json()["status"], "recorded")

            # Duplicate replay is cleanly deduplicated
            dup_otp = client.post("/api/v1/analytics/webhooks/resend", content=raw_otp, headers=hdr_otp)
            self.assertEqual(dup_otp.status_code, 200)
            self.assertEqual(dup_otp.json()["status"], "deduplicated")

            # Valid campaign delivery + human click + Apple MPP scanner open
            for sid, ev_payload in (
                ("msg_wh_c1", {"type": "email.delivered", "data": {"email_id": "re_msg_camp_001", "to": ["amina@example.com"]}}),
                ("msg_wh_c2", {"type": "email.opened", "data": {"email_id": "re_msg_camp_001", "to": ["amina@example.com"], "userAgent": "Mozilla/5.0 Chrome/126"}}),
                ("msg_wh_c3", {"type": "email.opened", "data": {"email_id": "re_msg_camp_001", "to": ["amina@example.com"], "userAgent": "AppleImageProxy/1.0"}}),
                ("msg_wh_c4", {"type": "email.clicked", "data": {"email_id": "re_msg_camp_001", "to": ["amina@example.com"], "click": {"link": "https://suqafuran.com/deals", "userAgent": "Mozilla/5.0 Chrome/126"}}}),
            ):
                raw_b, hdr_b = _sign_webhook(sid, ev_payload)
                res_b = client.post("/api/v1/analytics/webhooks/resend", content=raw_b, headers=hdr_b)
                self.assertEqual(res_b.status_code, 200)

        # Verify OTP intelligence endpoint
        otp_rep = client.get("/api/v1/analytics/otp").json()
        self.assertEqual(otp_rep["summary"]["codes_requested"], 1)
        self.assertEqual(otp_rep["summary"]["codes_dispatched"], 1)
        self.assertEqual(otp_rep["summary"]["codes_delivered_confirmed"], 1)
        self.assertEqual(otp_rep["summary"]["verification_succeeded"], 1)

        # Verify Password Reset intelligence + suspicious flag
        pr_rep = client.get("/api/v1/analytics/password-resets").json()
        self.assertEqual(pr_rep["summary"]["reset_requests"], 3)
        self.assertEqual(pr_rep["summary"]["successful_resets"], 1)
        self.assertEqual(len(pr_rep["suspicious_activity_flags"]), 1)

        # Verify Marketing Campaign intelligence & scanner filtering
        camp_rep = client.get("/api/v1/analytics/emails/campaigns?campaign_id=camp_eid_2026").json()
        self.assertEqual(len(camp_rep["campaigns"]), 1)
        c0 = camp_rep["campaigns"][0]
        self.assertEqual(c0["delivered"], 1)
        self.assertEqual(c0["measured_opens_total"], 2)  # 1 direct + 1 AppleImageProxy
        self.assertEqual(c0["unique_measured_opens"], 1)  # scanner excluded!
        self.assertEqual(c0["unique_measured_clicks"], 1)
        rec0 = camp_rep["recipient_engagement"][0]
        self.assertEqual(rec0["registered_name"], "Amina Hassan")
        self.assertEqual(rec0["email_address"], "amina@example.com")

    def test_messaging_metadata_and_city_intelligence_and_rbac(self):
        with Session(self.test_engine) as db:
            buyer, seller, admin = self._seed_users(db)

            # Buyer in Kisumu sends message to Seller in Mombasa; Seller replies; Buyer reads
            vi_comms.record_message_event(
                "conversation_started", sender_user_id=101, recipient_user_id=202,
                message_id=501, conversation_id=900, sender_account_type="buyer",
                recipient_account_type="seller", delivery_status="accepted",
                platform="android", sender_country="Kenya", sender_city="Kisumu", db=db,
            )
            vi_comms.record_message_event(
                "message_sent", sender_user_id=101, recipient_user_id=202,
                message_id=501, conversation_id=900, sender_account_type="buyer",
                recipient_account_type="seller", delivery_status="delivered", has_attachment=True,
                platform="android", sender_country="Kenya", sender_city="Kisumu", db=db,
            )
            vi_comms.record_message_event(
                "message_sent", sender_user_id=202, recipient_user_id=101,
                message_id=502, conversation_id=900, sender_account_type="seller",
                recipient_account_type="buyer", delivery_status="delivered",
                platform="web", sender_country="Kenya", sender_city="Mombasa", db=db,
            )
            vi_comms.record_message_event(
                "message_read", sender_user_id=202, recipient_user_id=101,
                conversation_id=900, sender_account_type="seller",
                recipient_account_type="buyer", delivery_status="read",
                platform="android", recipient_country="Kenya", recipient_city="Kisumu",
                read_at=datetime.now(timezone.utc), db=db,
            )

        # Multi-city visitor events (Nairobi, Eldoret, and Unknown City)
        for idx, (city, lat, lon) in enumerate([("Nairobi", -1.29, 36.82), ("Eldoret", 0.51, 35.27), (None, None, None)]):
            geo = GeoInfo(country="Kenya", country_code="KE", city=city, latitude=lat, longitude=lon, trusted_source="cloudflare")
            event_processor.persist_events_batch(
                [AnalyticsEventIn(
                    event_id=str(uuid.uuid4()), event_name="view_item",
                    session_id=f"sess_city_{idx}", anonymous_id=f"anon_city_{idx}",
                    platform="web", event_properties={"listing_id": 700 + idx},
                )],
                authenticated_user_id=101 if idx == 0 else None,
                geo=geo, device_type="mobile", os_name="Android", browser_name="Chrome",
            )

        # Non-admin buyer must get 403 on ALL restricted extended endpoints
        buyer_app = _build_test_app(self.test_engine, current_user_override=lambda: buyer)
        buyer_client = TestClient(buyer_app)
        for path in (
            "/api/v1/analytics/visitors/live",
            "/api/v1/analytics/visitors/101/profile",
            "/api/v1/analytics/otp",
            "/api/v1/analytics/password-resets",
            "/api/v1/analytics/emails/transactional",
            "/api/v1/analytics/emails/campaigns",
            "/api/v1/analytics/messaging",
            "/api/v1/analytics/messaging/conversations/900",
            "/api/v1/analytics/cities",
        ):
            self.assertEqual(buyer_client.get(path).status_code, 403, f"Expected 403 on {path}")

        # Admin succeeds on messaging & city endpoints
        admin_app = _build_test_app(self.test_engine, current_user_override=lambda: admin)
        admin_client = TestClient(admin_app)

        msg_rep = admin_client.get("/api/v1/analytics/messaging").json()
        self.assertEqual(msg_rep["summary"]["total_messages_sent"], 2)
        self.assertEqual(msg_rep["summary"]["new_conversations"], 1)
        rel_names = {(r["sender_name"], r["recipient_name"]) for r in msg_rep["communication_relationships"]}
        self.assertIn(("Amina Hassan", "Kamau Electronics"), rel_names)
        self.assertIn(("Kamau Electronics", "Amina Hassan"), rel_names)

        # Metadata-only conversation timeline contains ZERO message content field
        conv_tl = admin_client.get("/api/v1/analytics/messaging/conversations/900").json()
        self.assertEqual(len(conv_tl["events"]), 4)
        for ev in conv_tl["events"]:
            self.assertNotIn("content", ev)
            self.assertNotIn("message_text", ev)

        # City intelligence returns Nairobi, Eldoret, and explicit 'Unknown City'
        city_rep = admin_client.get("/api/v1/analytics/cities").json()
        cities_found = {c["city"] for c in city_rep["cities_overview"]}
        self.assertIn("Nairobi", cities_found)
        self.assertIn("Eldoret", cities_found)
        self.assertIn("Unknown City", cities_found)
        msg_cities = {c["city"] for c in city_rep["messaging_by_city"]}
        self.assertIn("Kisumu", msg_cities)
        self.assertIn("Mombasa", msg_cities)


# ─── 8. Automated Scheduled EAT Intelligence Reports & Critical Alerts ───────

class TestAutomatedIntelligenceReportsAndAlerts(_IsolatedAnalyticsTestCase):
    def _seed_production_analytics(self, db: Session, base_utc: datetime):
        user_buyer = User(
            id=501,
            email="fatuma@example.com",
            full_name="Fatuma Mohamed",
            hashed_password="x",
            is_active=True,
            is_verified=True,
            created_at=(base_utc - timedelta(hours=1)).replace(tzinfo=None),
        )
        user_seller = User(
            id=502,
            email="hassan.shop@example.com",
            full_name="Hassan Solar Hub",
            business_name="Hassan Solar Hub",
            hashed_password="x",
            is_active=True,
            is_verified=True,
            is_agent=True,
            created_at=(base_utc - timedelta(hours=1)).replace(tzinfo=None),
        )
        admin_user = User(
            id=500,
            email="admin@suqafuran.com",
            full_name="Suqafuran Admin",
            hashed_password="x",
            is_active=True,
            is_admin=True,
            created_at=(base_utc - timedelta(days=5)).replace(tzinfo=None),
        )
        db.add_all([user_buyer, user_seller, admin_user])
        db.commit()

        db.add(
            AnalyticsSession(
                session_id="sess_rep_1",
                anonymous_id="anon_rep_1",
                user_id=501,
                is_registered=True,
                is_returning=False,
                account_type="buyer",
                current_activity="viewing_listing",
                platform="web",
                country="Kenya",
                city="Nairobi",
                page_views=6,
                searches_count=2,
                products_viewed_count=3,
                started_at=base_utc - timedelta(hours=2),
                last_seen_at=base_utc - timedelta(minutes=10),
                duration_seconds=240,
            )
        )
        db.add(
            AnalyticsSession(
                session_id="sess_rep_2",
                anonymous_id="anon_rep_2",
                user_id=None,
                is_registered=False,
                is_returning=True,
                account_type="anonymous",
                platform="android",
                country="Kenya",
                city="Mombasa",
                page_views=3,
                searches_count=1,
                started_at=base_utc - timedelta(hours=1),
                last_seen_at=base_utc - timedelta(minutes=5),
                duration_seconds=90,
            )
        )
        db.add(
            AnalyticsSearchLog(
                event_id="ev_srch_1",
                session_id="sess_rep_1",
                anonymous_id="anon_rep_1",
                user_id=501,
                platform="web",
                query_raw="Samsung Galaxy S24",
                query_normalized="samsung galaxy s24",
                results_count=12,
                is_zero_result=False,
                clicked_result=True,
                country="Kenya",
                city="Nairobi",
                searched_at=base_utc - timedelta(hours=1, minutes=30),
            )
        )
        db.add(
            AnalyticsSearchLog(
                event_id="ev_srch_2",
                session_id="sess_rep_2",
                anonymous_id="anon_rep_2",
                platform="android",
                query_raw="Tesla Powerwall Kenya",
                query_normalized="tesla powerwall kenya",
                results_count=0,
                is_zero_result=True,
                country="Kenya",
                city="Mombasa",
                searched_at=base_utc - timedelta(minutes=45),
            )
        )
        db.add(
            AnalyticsOtpEvent(
                event_id="ev_otp_1",
                event_name="otp_requested",
                purpose="registration",
                channel="email",
                provider="resend",
                identifier_hash="hash_fatuma",
                platform="web",
                country="Kenya",
                city="Nairobi",
                delivery_status="requested",
                occurred_at=base_utc - timedelta(hours=1),
            )
        )
        db.add(
            AnalyticsOtpEvent(
                event_id="ev_otp_2",
                event_name="otp_verification_succeeded",
                purpose="registration",
                channel="email",
                provider="resend",
                identifier_hash="hash_fatuma",
                platform="web",
                country="Kenya",
                city="Nairobi",
                delivery_status="verified",
                latency_seconds=24.5,
                occurred_at=base_utc - timedelta(minutes=59),
            )
        )
        db.add(
            AnalyticsEmailEvent(
                event_id="ev_em_1",
                email_scope="marketing",
                email_category="marketing_campaign",
                campaign_id="camp_ramadan_2026",
                campaign_name="Ramadan Deals",
                provider="resend",
                event_type="sent",
                occurred_at=base_utc - timedelta(hours=1),
            )
        )
        db.add(
            AnalyticsEmailEvent(
                event_id="ev_em_2",
                email_scope="marketing",
                email_category="marketing_campaign",
                campaign_id="camp_ramadan_2026",
                campaign_name="Ramadan Deals",
                provider="resend",
                event_type="opened",
                is_automated_scanner=False,
                occurred_at=base_utc - timedelta(minutes=40),
            )
        )
        db.add(
            AnalyticsMessageEvent(
                event_id="ev_msg_1",
                event_name="message_sent",
                message_id=1001,
                conversation_id=301,
                sender_user_id=501,
                recipient_user_id=502,
                sender_account_type="buyer",
                recipient_account_type="seller",
                delivery_status="sent",
                platform="web",
                sender_country="Kenya",
                sender_city="Nairobi",
                response_time_seconds=180.0,
                occurred_at=base_utc - timedelta(minutes=30),
            )
        )
        db.commit()
        return admin_user, user_buyer

    def test_eat_windows_html_rendering_deduplication_and_retries(self):
        from app.modules.analytics import reporting as vi_rep

        # 2026-12-06 12:10 EAT == 2026-12-06 09:10 UTC
        midday_utc = datetime(2026, 12, 6, 9, 10, tzinfo=timezone.utc)
        morning_utc = datetime(2026, 12, 6, 4, 5, tzinfo=timezone.utc)   # 07:05 EAT
        evening_utc = datetime(2026, 12, 6, 14, 10, tzinfo=timezone.utc) # 17:10 EAT

        w_morn = vi_rep.compute_report_window("morning", now_utc=morning_utc)
        w_mid = vi_rep.compute_report_window("midday", now_utc=midday_utc)
        w_eve = vi_rep.compute_report_window("evening", now_utc=evening_utc)

        self.assertEqual(w_morn["timezone_name"], "Africa/Nairobi")
        self.assertEqual(w_morn["report_date_eat"], "2026-12-06")
        self.assertFalse(w_morn["is_partial_period"])
        self.assertTrue(w_mid["is_partial_period"])
        self.assertIn("07:00", w_mid["period_label"])
        self.assertTrue(w_eve["is_partial_period"])

        with Session(self.test_engine) as db:
            self._seed_production_analytics(db, midday_utc)

            # Render midday report HTML and verify real data + zero secrets + Grafana CTA
            mid_data = vi_rep.collect_report_data(db, "midday", now_utc=midday_utc)
            self.assertEqual(mid_data["visitors"]["unique_visitors"], 2)
            self.assertEqual(mid_data["funnel"]["new_registrations"], 2)
            self.assertEqual(mid_data["funnel"]["seller_signups"], 1)
            self.assertEqual(mid_data["funnel"]["buyer_signups"], 1)
            self.assertEqual(mid_data["search"]["zero_result_searches"], 1)
            self.assertEqual(mid_data["messaging"]["messages_sent"], 1)
            self.assertEqual(mid_data["registered_visitors"][0]["full_name"], "Fatuma Mohamed")

            subject, html = vi_rep.render_intelligence_report_html(mid_data)
            self.assertIn("Midday Intelligence Report", subject)
            self.assertIn("Incomplete Reporting Period", html)
            self.assertIn("Fatuma Mohamed", html)
            self.assertIn("tesla powerwall kenya", html.lower())
            self.assertIn("https://monitor.suqafuran.com", html)
            self.assertIn("Measured Opens", html)
            # Regression: never double-escape HTML entities (&amp;amp;) and include semantic headers/color-scheme
            self.assertNotIn("&amp;amp;", html)
            self.assertIn('scope="col"', html)
            self.assertIn("color-scheme", html)

            # Test retry on transient failure + CC pass-through + duplicate scheduled prevention
            call_log = []

            def _flaky_dispatch(to_email, subject, html_content, preferred_provider="resend", unsub_url=None, cc=None):
                call_log.append((to_email, cc, preferred_provider))
                if len(call_log) == 1:
                    return False, "Resend", "Temporary 503"
                vi_rep.email_dispatcher.last_message_id = "re_msg_ok_123"
                return True, "Resend", None

            with patch.object(vi_rep.email_dispatcher, "dispatch", side_effect=_flaky_dispatch):
                # Schedule dispatcher at 12:10 EAT with 45m window triggers midday report once
                first_runs = vi_rep.dispatch_due_scheduled_reports(db, now_utc=midday_utc, grace_window_minutes=45)
                self.assertEqual(len(first_runs), 1)
                self.assertEqual(first_runs[0]["status"], "sent")
                self.assertEqual(first_runs[0]["attempt_count"], 2)
                self.assertEqual(first_runs[0]["recipients"], ["petergatitu61@gmail.com"])

                # Second scheduled run same EAT day MUST skip duplicate
                second_runs = vi_rep.dispatch_due_scheduled_reports(
                    db, now_utc=midday_utc + timedelta(minutes=5), grace_window_minutes=45
                )
                self.assertEqual(len(second_runs), 1)
                self.assertEqual(second_runs[0]["status"], "skipped_duplicate")

                # Default catch-up mode (grace_window_minutes=None) dispatches any unsent due reports later in the day
                evening_catchup = vi_rep.dispatch_due_scheduled_reports(
                    db, now_utc=midday_utc + timedelta(hours=6, minutes=20)
                )
                self.assertEqual([r["report_type"] for r in evening_catchup], ["morning", "midday", "evening"])
                self.assertEqual([r["status"] for r in evening_catchup], ["sent", "skipped_duplicate", "sent"])

    def test_critical_alerts_fire_immediately_with_cooldown_deduplication(self):
        from app.modules.analytics import critical_alerts as vi_alerts

        now_utc = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)
        with Session(self.test_engine) as db:
            # Seed 6 OTP delivery failures in 15m + 5 failed OTP verifications for one account
            for i in range(6):
                db.add(
                    AnalyticsOtpEvent(
                        event_id=f"crit_otp_fail_{i}",
                        event_name="otp_delivery_failed",
                        purpose="registration",
                        channel="email",
                        provider="resend",
                        identifier_hash="susp_hash_abc",
                        delivery_status="failed",
                        occurred_at=now_utc - timedelta(minutes=3),
                    )
                )
            for i in range(5):
                db.add(
                    AnalyticsOtpEvent(
                        event_id=f"crit_auth_susp_{i}",
                        event_name="password_reset_failed",
                        purpose="password_reset",
                        channel="email",
                        provider="resend",
                        identifier_hash="susp_hash_abc",
                        delivery_status="failed",
                        occurred_at=now_utc - timedelta(minutes=5),
                    )
                )
            db.commit()

            sent_alerts = []

            def _mock_dispatch(to_email, subject, html_content, preferred_provider="resend", unsub_url=None, cc=None):
                sent_alerts.append((to_email, subject))
                vi_alerts.email_dispatcher.last_message_id = "re_alert_1"
                return True, "Resend", None

            with patch.object(vi_alerts.email_dispatcher, "dispatch", side_effect=_mock_dispatch):
                res1 = vi_alerts.evaluate_and_dispatch_critical_alerts(db, now_utc=now_utc, cooldown_minutes=30)
                types_fired = {r["alert_type"] for r in res1 if r["status"] == "sent"}
                self.assertIn("otp_delivery_failures", types_fired)
                self.assertIn("suspicious_auth_activity", types_fired)
                self.assertGreaterEqual(len(sent_alerts), 2)

                # Re-running 5 minutes later MUST suppress duplicates via cooldown
                prev_count = len(sent_alerts)
                res2 = vi_alerts.evaluate_and_dispatch_critical_alerts(
                    db, now_utc=now_utc + timedelta(minutes=5), cooldown_minutes=30
                )
                self.assertTrue(all(r["status"] == "suppressed_cooldown" for r in res2))
                self.assertEqual(len(sent_alerts), prev_count)

    def test_report_admin_apis_rbac_schedule_config_preview_and_send(self):
        from app.modules.analytics import reporting as vi_rep

        now_utc = datetime.now(timezone.utc)
        with Session(self.test_engine) as db:
            self._seed_production_analytics(db, now_utc)
        admin = SimpleNamespace(id=500, is_active=True, is_admin=True)
        buyer = SimpleNamespace(id=501, is_active=True, is_admin=False)

        # Non-admin must receive 403 on all report/alert endpoints
        buyer_client = TestClient(_build_test_app(self.test_engine, current_user_override=lambda: buyer))
        self.assertEqual(buyer_client.get("/api/v1/analytics/reports/schedules").status_code, 403)
        self.assertEqual(buyer_client.get("/api/v1/analytics/reports/history").status_code, 403)
        self.assertEqual(buyer_client.get("/api/v1/analytics/reports/preview/morning").status_code, 403)
        self.assertEqual(buyer_client.post("/api/v1/analytics/reports/send/morning").status_code, 403)
        self.assertEqual(buyer_client.get("/api/v1/analytics/alerts/history").status_code, 403)

        admin_client = TestClient(_build_test_app(self.test_engine, current_user_override=lambda: admin))
        scheds = admin_client.get("/api/v1/analytics/reports/schedules").json()["schedules"]
        self.assertEqual([s["report_type"] for s in scheds], ["morning", "midday", "evening"])
        self.assertEqual([s["schedule_hour_eat"] for s in scheds], [7, 12, 17])
        self.assertEqual(scheds[0]["recipients"], ["petergatitu61@gmail.com"])

        # Update schedule recipients, CC, and enabled flag
        upd = admin_client.put(
            "/api/v1/analytics/reports/schedules/evening",
            json={
                "recipients": ["petergatitu61@gmail.com"],
                "cc_recipients": ["ops@suqafuran.com"],
                "enabled": True,
                "schedule_hour_eat": 17,
                "schedule_minute_eat": 15,
            },
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json()["cc_recipients"], ["ops@suqafuran.com"])
        self.assertEqual(upd.json()["schedule_time_label"], "17:15 EAT")

        # HTML Preview renders cleanly
        prev = admin_client.get("/api/v1/analytics/reports/preview/evening")
        self.assertEqual(prev.status_code, 200)
        self.assertIn("Evening Intelligence Report", prev.text)
        self.assertIn("https://monitor.suqafuran.com", prev.text)

        # Manual send records history + passes CC
        captured = []

        def _ok_dispatch(to_email, subject, html_content, preferred_provider="resend", unsub_url=None, cc=None):
            captured.append((to_email, cc))
            vi_rep.email_dispatcher.last_message_id = "re_manual_99"
            return True, "Resend", None

        with patch.object(vi_rep.email_dispatcher, "dispatch", side_effect=_ok_dispatch):
            send_res = admin_client.post("/api/v1/analytics/reports/send/evening")
            self.assertEqual(send_res.status_code, 200)
            self.assertEqual(send_res.json()["status"], "sent")
            self.assertEqual(captured, [("petergatitu61@gmail.com", ["ops@suqafuran.com"])])

        hist = admin_client.get("/api/v1/analytics/reports/history").json()["items"]
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0]["status"], "sent")
        self.assertEqual(hist[0]["provider_used"], "Resend")


if __name__ == "__main__":
    unittest.main()
