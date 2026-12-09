"""Tests for Suqafuran Marketing Dash growth analytics, attribution, seller activation, and Grafana provisioning."""

import json
import os
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

os.environ.setdefault("TESTING", "true")
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("SECRET_KEY", "test_secret_key_for_marketing_dash_tests_1234567890")

from app.api import deps
from app.core.config import settings
from app.models.listing import Category, Listing
from app.models.marketplace_conversation import MarketplaceConversation
from app.models.message import Message
from app.models.mobile_money import MobileTransaction
from app.models.order import Order, OrderItem, OrderStatus
from app.models.seller_profile import SellerProfile
from app.models.user import User
from app.modules.analytics import models as _vi_models  # noqa: F401
from app.modules.analytics.router import router as visitor_analytics_router

app = FastAPI()
app.include_router(visitor_analytics_router, prefix="/api/v1/analytics")
from app.modules.analytics.event_processor import persist_events_batch
from app.modules.analytics.geoip import GeoInfo
from app.modules.analytics.growth_repository import (
    get_buyer_funnel_summary,
    get_inventory_liquidity_summary,
    get_marketing_attribution_summary,
    get_retention_churn_summary,
    get_seller_activation_summary,
    get_seller_drilldown,
    get_traffic_quality_summary,
    get_transactions_revenue_summary,
    import_campaign_spend,
    upsert_marketing_campaign,
)
from app.modules.analytics.models import (
    AnalyticsAccountDeactivation,
    AnalyticsAttributionTouch,
    AnalyticsAuditLog,
    AnalyticsCampaignSpend,
    AnalyticsEvent,
    AnalyticsMarketingCampaign,
    AnalyticsSearchLog,
    AnalyticsSession,
)
from app.modules.analytics.schemas import AnalyticsEventIn


class TestMarketingDashGrowthSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        cls.tables = [
            User.__table__,
            SellerProfile.__table__,
            Category.__table__,
            Listing.__table__,
            Order.__table__,
            OrderItem.__table__,
            MobileTransaction.__table__,
            MarketplaceConversation.__table__,
            Message.__table__,
            AnalyticsSession.__table__,
            AnalyticsEvent.__table__,
            AnalyticsSearchLog.__table__,
            AnalyticsMarketingCampaign.__table__,
            AnalyticsCampaignSpend.__table__,
            AnalyticsAttributionTouch.__table__,
            AnalyticsAccountDeactivation.__table__,
            AnalyticsAuditLog.__table__,
        ]
        SQLModel.metadata.create_all(cls.engine, tables=cls.tables)

    def setUp(self) -> None:
        with self.engine.begin() as conn:
            for tbl in reversed(self.tables):
                conn.execute(tbl.delete())

    def test_first_last_touch_utm_persistence_and_internal_test_filter(self) -> None:
        from app.modules.analytics import event_processor as ep

        orig_engine = ep.engine
        orig_ips = settings.ANALYTICS_INTERNAL_IPS
        ep.engine = self.engine
        settings.ANALYTICS_INTERNAL_IPS = "10.99.99.99"
        try:
            with Session(self.engine) as db:
                buyer = User(email="buyer1@test.com", full_name="Buyer One", is_agent=False)
                db.add(buyer)
                db.commit()
                db.refresh(buyer)
                buyer_id = buyer.id

            geo = GeoInfo(country="Kenya", country_code="KE", region="Nairobi", city="Nairobi", trusted_source="cloudflare")
            ev1 = AnalyticsEventIn(
                event_id=str(uuid4()),
                event_name="page_view",
                session_id="sess_attr_001",
                anonymous_id="anon_attr_001",
                platform="web",
                page_url="/?utm_source=tiktok&utm_medium=paid_social&utm_campaign=nairobi_q4",
                utm_source="tiktok",
                utm_medium="paid_social",
                utm_campaign="nairobi_q4",
                utm_content="video_1",
                utm_term="phones",
                campaign_id="nairobi_q4",
            )
            persist_events_batch(
                [ev1],
                authenticated_user_id=None,
                geo=geo,
                device_type="mobile",
                os_name="Android",
                browser_name="Chrome",
                client_ip="41.90.1.1",
            )

            ev2 = AnalyticsEventIn(
                event_id=str(uuid4()),
                event_name="sign_up_completed",
                session_id="sess_attr_001",
                anonymous_id="anon_attr_001",
                platform="web",
                page_url="/signup",
                utm_source="google",
                utm_medium="cpc",
                utm_campaign="brand_search",
            )
            persist_events_batch(
                [ev2],
                authenticated_user_id=buyer_id,
                geo=geo,
                device_type="mobile",
                os_name="Android",
                browser_name="Chrome",
                client_ip="41.90.1.1",
            )

            # Internal test session should be marked is_test=True
            ev_test = AnalyticsEventIn(
                event_id=str(uuid4()),
                event_name="page_view",
                session_id="sess_internal_001",
                anonymous_id="anon_internal_001",
                platform="web",
                page_url="/",
            )
            persist_events_batch(
                [ev_test],
                authenticated_user_id=None,
                geo=geo,
                device_type="desktop",
                os_name="macOS",
                browser_name="Chrome",
                client_ip="10.99.99.99",
            )

            with Session(self.engine) as db:
                sess = db.get(AnalyticsSession, "sess_attr_001")
                self.assertEqual(sess.first_touch_source, "tiktok")
                self.assertEqual(sess.last_touch_source, "google")
                self.assertEqual(sess.user_id, buyer_id)
                self.assertFalse(sess.is_test)

                test_sess = db.get(AnalyticsSession, "sess_internal_001")
                self.assertTrue(test_sess.is_test)

                qual = get_traffic_quality_summary(db, days=7)
                self.assertEqual(qual["genuine_sessions"], 1)
                self.assertEqual(qual["internal_testing_sessions"], 1)
        finally:
            ep.engine = orig_engine
            settings.ANALYTICS_INTERNAL_IPS = orig_ips

    def test_campaign_spend_unavailable_vs_roas_and_seller_activation(self) -> None:
        with Session(self.engine) as db:
            cat = Category(name_en="Phones", name_so="Telefoono", slug="phones", icon_name="smartphone")
            db.add(cat)
            seller_active = User(email="seller1@test.com", full_name="Amina Seller", is_agent=True, business_name="Amina Electronics")
            seller_pending = User(email="seller2@test.com", full_name="John Pending", is_agent=True, business_name=None)
            buyer = User(email="buyer2@test.com", full_name="Ali Buyer", is_agent=False)
            db.add(seller_active)
            db.add(seller_pending)
            db.add(buyer)
            db.commit()
            db.refresh(cat)
            db.refresh(seller_active)
            db.refresh(seller_pending)
            db.refresh(buyer)

            db.add(SellerProfile(seller_id=seller_active.id, shop_name="Amina Electronics", phone="+254700111222", email="seller1@test.com", location="Nairobi"))
            l_pub = Listing(
                title_en="iPhone 15",
                description_en="Clean",
                price=85000,
                location="Nairobi",
                condition="New",
                category_id=cat.id,
                owner_id=seller_active.id,
                status="active",
                approval_status="approved",
                views=50,
                leads=0,
            )
            l_ext = Listing(
                title_en="Pixel 8",
                description_en="External",
                price=50000,
                location="Nairobi",
                condition="Used",
                category_id=cat.id,
                owner_id=seller_active.id,
                status="closed",
                approval_status="approved",
                is_sold=True,
                sold_via="external",
                sold_at=datetime.now(timezone.utc),
            )
            db.add(l_pub)
            db.add(l_ext)
            db.commit()
            db.refresh(l_pub)

            order = Order(
                customer_id=buyer.id,
                seller_id=seller_active.id,
                subtotal=85000,
                service_fee=2500,
                total_amount=87500,
                customer_phone="+254700999888",
                status=OrderStatus.confirmed,
            )
            db.add(order)
            db.commit()
            db.refresh(order)
            db.add(OrderItem(order_id=order.id, product_id=l_pub.id, product_title="iPhone 15", quantity=1, unit_price=85000, subtotal=85000))

            db.add(
                AnalyticsSession(
                    session_id="sess_c1",
                    anonymous_id="anon_c1",
                    user_id=buyer.id,
                    is_registered=True,
                    traffic_channel="paid",
                    utm_source="facebook",
                    utm_campaign="fb_launch",
                    campaign_id="fb_launch",
                    first_touch_source="facebook",
                    country="Kenya",
                    country_code="KE",
                    city="Nairobi",
                )
            )
            db.commit()

            upsert_marketing_campaign(
                db,
                {
                    "campaign_id": "fb_launch",
                    "name": "Facebook Launch",
                    "channel": "paid_social",
                    "budget": 10000.0,
                    "target_registrations": 10,
                    "target_activated_sellers": 2,
                },
            )

            # Without spend data: cost metrics & ROAS MUST be None (unavailable), never 0
            attr_no_spend = get_marketing_attribution_summary(db, days=30, campaign_id="fb_launch")
            self.assertFalse(attr_no_spend["spend_available"])
            self.assertIsNone(attr_no_spend["summary"]["total_expenditure"])
            self.assertIsNone(attr_no_spend["summary"]["roas"])

            # Import controlled spend
            import_campaign_spend(
                db,
                campaign_id="fb_launch",
                spend_date=datetime.now(timezone.utc).date(),
                amount=5000.0,
                notes="Meta Ads CSV import",
            )
            attr_with_spend = get_marketing_attribution_summary(db, days=30, campaign_id="fb_launch")
            self.assertTrue(attr_with_spend["spend_available"])
            self.assertEqual(attr_with_spend["summary"]["total_expenditure"], 5000.0)
            self.assertGreater(attr_with_spend["summary"]["roas"], 0.0)

            # Seller activation & drilldown
            act = get_seller_activation_summary(db, days=30)
            self.assertEqual(act["total_registered_sellers"], 2)
            self.assertEqual(act["activated_sellers"], 1)
            self.assertEqual(act["sellers_awaiting_activation"], 1)
            drill = get_seller_drilldown(db, limit=10)
            self.assertEqual(len(drill), 2)

            # Authoritative transactions vs external seller-reported sales
            tx = get_transactions_revenue_summary(db, days=30)
            self.assertEqual(tx["confirmed_transactions"], 1)
            self.assertEqual(tx["confirmed_gmv_kes"], 87500.0)
            self.assertEqual(tx["platform_commission_kes"], 2500.0)
            self.assertEqual(tx["seller_reported_external_sales"]["external_reported_sales_count"], 1)

            # Buyer funnel & liquidity
            bf = get_buyer_funnel_summary(db, days=30)
            self.assertEqual(bf["confirmed_orders"], 1)
            self.assertEqual(len(bf["high_view_low_enquiry_products"]), 1)
            liq = get_inventory_liquidity_summary(db)
            self.assertEqual(liq["published_products"], 1)

            # Retention & deactivation
            db.add(AnalyticsAccountDeactivation(user_id=seller_pending.id, account_type="seller", reason="No time"))
            db.commit()
            ret = get_retention_churn_summary(db, days=30)
            self.assertEqual(ret["deactivation_requests"], 1)

    def test_rbac_and_audit_logging_for_growth_endpoints(self) -> None:
        with Session(self.engine) as db:
            non_admin = User(email="normal@test.com", full_name="Normal User", is_admin=False)
            admin = User(email="admin@test.com", full_name="Admin User", is_admin=True)
            db.add(non_admin)
            db.add(admin)
            db.commit()
            db.refresh(non_admin)
            db.refresh(admin)

        def _get_test_db():
            with Session(self.engine) as s:
                yield s

        app.dependency_overrides[deps.get_db] = _get_test_db
        try:
            app.dependency_overrides[deps.get_current_user] = lambda: non_admin
            client = TestClient(app)
            self.assertEqual(client.get("/api/v1/analytics/growth/overview").status_code, 403)
            self.assertEqual(client.get("/api/v1/analytics/growth/sellers/drilldown").status_code, 403)

            app.dependency_overrides[deps.get_current_user] = lambda: admin
            res = client.get("/api/v1/analytics/growth/overview")
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["whatsapp_integration"]["status"], "unavailable")

            drill_res = client.get("/api/v1/analytics/growth/sellers/drilldown")
            self.assertEqual(drill_res.status_code, 200)

            with Session(self.engine) as db:
                logs = db.query(AnalyticsAuditLog).all()
                self.assertEqual(len(logs), 1)
                self.assertEqual(logs[0].action, "view_seller_drilldown")
        finally:
            app.dependency_overrides.clear()

    def test_grafana_marketing_dash_folder_and_dashboards_valid(self) -> None:
        prov_path = Path(__file__).resolve().parents[2] / "monitoring" / "grafana" / "provisioning" / "dashboards" / "dashboards.yml"
        prov = yaml.safe_load(prov_path.read_text(encoding="utf-8"))
        folders = [p.get("folder") for p in prov.get("providers", [])]
        self.assertIn("marketing dash", folders)

        dash_dir = prov_path.parent / "marketing-dash"
        json_files = sorted(dash_dir.glob("*.json"))
        self.assertEqual(len(json_files), 11)
        for jf in json_files:
            data = json.loads(jf.read_text(encoding="utf-8"))
            self.assertIn("marketing-dash", data.get("tags", []))
            self.assertGreater(len(data.get("panels", [])), 0)

        alerts_path = Path(__file__).resolve().parents[2] / "monitoring" / "grafana" / "provisioning" / "alerting" / "suqafuran-alerts.yml"
        alerts = yaml.safe_load(alerts_path.read_text(encoding="utf-8"))
        uids = {r["uid"] for g in alerts.get("groups", []) for r in g.get("rules", [])}
        self.assertIn("sqf_product_approval_backlog", uids)
        self.assertIn("sqf_campaign_budget_overrun", uids)

    def test_active_banners_redis_cache_avoids_db_pool(self) -> None:
        from unittest.mock import patch
        from app.api.api_v1.endpoints import advertising_public

        cached_payload = [
            {
                "id": 10,
                "seller_id": 1,
                "title": "Flash Sale",
                "subtitle": "Up to 40% off",
                "image_url": "https://res.cloudinary.com/demo/image/upload/banner.jpg",
                "mobile_image_url": None,
                "button_text": "Shop Now",
                "button_link": "/shops",
                "priority": 10,
                "placement": "hero",
            }
        ]
        with patch.object(advertising_public, "get_cached_active_banners", return_value=cached_payload):
            with patch.object(advertising_public, "SessionLocal", side_effect=AssertionError("Should not open DB session on cache hit")):
                res = advertising_public.get_active_banners(placement="hero")
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0].image_url, "https://res.cloudinary.com/demo/image/upload/banner.jpg")
