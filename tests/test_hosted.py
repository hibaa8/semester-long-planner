import os
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from planner.api import GUEST_COOKIE, create_app, identity


class HostedPlanner(unittest.TestCase):
    def test_authenticated_requests_require_columbia_email(self):
        email = ["student@columbia.edu"]
        owner = uuid4()
        real_client = httpx.AsyncClient

        def respond(request):
            self.assertEqual(request.url.path, "/auth/v1/user")
            return httpx.Response(200, json={
                "id": str(owner), "role": "authenticated", "email": email[0],
            })

        with patch.dict(os.environ, {"SUPABASE_URL": "https://example.supabase.co",
                                  "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test"}), \
             patch("planner.api.httpx.AsyncClient", side_effect=lambda **kwargs: real_client(
                 transport=httpx.MockTransport(respond), **kwargs)):
            with TestClient(create_app()) as client:
                headers = {"Authorization": "Bearer test-session"}
                for address in ("student@columbia.edu", "STUDENT@COLUMBIA.EDU"):
                    email[0] = address
                    self.assertEqual(client.get("/v1/profile", headers=headers).status_code, 200)
                for address in ("student@gmail.com", "student@alumni.columbia.edu",
                                "student@columbia.edu.evil.com", ""):
                    email[0] = address
                    result = client.get("/v1/profile", headers=headers)
                    self.assertEqual(result.status_code, 403, address)
                    self.assertIn("columbia.edu", result.json()["detail"])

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
                self.assertEqual(client.post("/v1/transcripts/extract-image-text", content="COMS W3134 Data Structures 3 A").status_code, 401)

    def test_hosted_transcript_file_endpoint_rejects_raw_images_and_oversized_files(self):
        with patch.dict(os.environ, {"VERCEL": "1"}):
            app = create_app()
            app.dependency_overrides[identity] = uuid4
            with TestClient(app) as client:
                self.assertEqual(client.post("/v1/transcripts/extract", content=b"\x89PNG\r\n\x1a\n").status_code, 422)
                self.assertEqual(client.post("/v1/transcripts/extract", content=b"x" * 4_000_001).status_code, 413)

    def test_hosted_browser_ocr_returns_reviewable_course_rows_without_saving(self):
        with patch.dict(os.environ, {"VERCEL": "1"}):
            app = create_app()
            owner = uuid4()
            app.dependency_overrides[identity] = lambda: owner
            with TestClient(app) as client:
                endpoint = "/v1/transcripts/extract-image-text"
                result = client.post(endpoint, content="COMS W3134 Data Structures 3 A\nMATH UN2015 Linear Algebra IN PROGRESS")
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.json(), {"method": "image_ocr", "courses": [
                    {"code": "COMS W3134", "title": "Data Structures", "status": "completed"},
                    {"code": "MATH UN2015", "title": "Linear Algebra", "status": "not_completed"},
                ]})
                self.assertEqual(client.post(endpoint, content=b"\xff").status_code, 422)
                self.assertEqual(client.post(endpoint, content=b"x" * 128_001).status_code, 413)
                self.assertIsNone(client.get("/v1/profile").json())
