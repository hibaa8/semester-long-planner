import os
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from planner.api import GUEST_COOKIE, create_app, identity


class HostedPlanner(unittest.TestCase):
    def test_guest_mode_profiles_are_private_to_each_browser(self):
        with patch.dict(os.environ, {"PLANNER_CATALOG_DATABASE_URL": "", "VERCEL": "1", "OPENAI_API_KEY": "unused"}):
            app = create_app(guest_mode=True)
            with TestClient(app, base_url="https://planner.test") as first, TestClient(
                app, base_url="https://planner.test"
            ) as second:
                self.assertEqual(first.get("/v1/profile").status_code, 401)
                setup = first.get("/v1/session/config")
                self.assertFalse(setup.json()["sign_in_required"])
                self.assertTrue(setup.json()["guest_mode"])
                self.assertNotIn("supabase_key", setup.json())
                cookie = setup.headers["set-cookie"]
                self.assertIn("HttpOnly", cookie)
                self.assertIn("Secure", cookie)
                self.assertEqual(setup.headers["cache-control"], "private, no-store")
                self.assertNotIn("set-cookie", first.get("/v1/session/config").headers)
                profile = {"school": "SEAS", "major": "Computer Science", "year": 2, "term": "2027-spring",
                           "graduation_term": "2029-spring", "max_credits": 18, "interests": ["AI"]}
                self.assertEqual(first.put("/v1/profile", json=profile).status_code, 200)
                self.assertEqual(first.get("/v1/profile").json()["interests"], ["AI"])
                second.get("/v1/session/config")
                self.assertNotEqual(first.cookies[GUEST_COOKIE], second.cookies[GUEST_COOKIE])
                self.assertIsNone(second.get("/v1/profile").json())
                self.assertEqual(second.get("/v1/calendar/connect").status_code, 403)

    def test_config_exposes_only_a_publishable_key_and_requires_bearer(self):
        values = {
            "VERCEL": "1",
            "SUPABASE_URL": "https://example.supabase.co",
            "PLANNER_CATALOG_DATABASE_URL": "postgresql://localhost/test",
        }
        with patch.dict(os.environ, {**values, "SUPABASE_PUBLISHABLE_KEY": "sb_secret_test"}):
            with TestClient(create_app(cloud_students=True)) as client:
                response = client.get("/v1/session/config")
                self.assertEqual(response.status_code, 503)
                self.assertNotIn("sb_secret_test", response.text)
        with patch.dict(os.environ, {**values, "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test"}):
            with TestClient(create_app(cloud_students=True)) as client:
                config = client.get("/v1/session/config").json()
                self.assertTrue(config["sign_in_required"])
                self.assertEqual(config["transcript_limit"], 4_000_000)
                self.assertFalse(config["transcript_ocr"])
                self.assertEqual(config["supabase_key"], "sb_publishable_test")
                self.assertEqual(client.get("/v1/profile").status_code, 401)

    def test_hosted_transcript_rejects_images_and_oversized_files(self):
        with patch.dict(os.environ, {"VERCEL": "1"}):
            app = create_app()
            app.dependency_overrides[identity] = uuid4
            with TestClient(app) as client:
                self.assertEqual(client.post("/v1/transcripts/extract", content=b"\x89PNG\r\n\x1a\n").status_code, 422)
                self.assertEqual(client.post("/v1/transcripts/extract", content=b"x" * 4_000_001).status_code, 413)
