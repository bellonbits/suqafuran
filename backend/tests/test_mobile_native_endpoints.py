import unittest
from fastapi.testclient import TestClient

from app.main import app


class TestMobileNativeEndpoints(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_android_asset_links_served_as_json(self):
        resp = self.client.get("/.well-known/assetlinks.json")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("application/json", resp.headers.get("content-type", ""))
        payload = resp.json()
        self.assertEqual(payload[0]["target"]["package_name"], "com.suqafuran.app")
        self.assertTrue(len(payload[0]["target"]["sha256_cert_fingerprints"]) >= 1)

    def test_apple_app_site_association_served_as_json(self):
        resp = self.client.get("/.well-known/apple-app-site-association")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("application/json", resp.headers.get("content-type", ""))
        payload = resp.json()
        detail = payload["applinks"]["details"][0]
        self.assertEqual(detail["appID"], "2969422VU2.com.suqafuran.app")
        components = [c["/"] for c in detail["components"]]
        for expected in ["/listing/*", "/shop/*", "/category/*", "/login*", "/signup*", "/reset-password*"]:
            self.assertIn(expected, components)


if __name__ == "__main__":
    unittest.main()
