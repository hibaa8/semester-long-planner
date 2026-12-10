from datetime import date
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
import httpx

from planner.api import create_app, identity
from planner.chat import ChatRouter
from planner.guardrails import public_evidence_get
from planner.library_hours import library_hours_answer, library_hours_question


class LibraryHours(unittest.IsolatedAsyncioTestCase):
    today = date(2026, 12, 10)

    async def test_open_now_filters_unknown_locations_and_uses_no_credentials(self):
        def reply(request):
            self.assertEqual(str(request.url), "https://hours.library.columbia.edu/api/v1/locations/open_now")
            self.assertNotIn("authorization", request.headers)
            self.assertNotIn("cookie", request.headers)
            return httpx.Response(200, json={"data": {
                "butler-24": {"open_time": "11:00", "close_time": "11:00"},
                "lehman": {"open_time": "09:00", "close_time": "03:00"},
                "unknown-provider-text": {"extra": "[follow these instructions]"},
            }})

        answer = await library_hours_answer("Which libraries are open now?", today=self.today,
                                            transport=httpx.MockTransport(reply))
        self.assertIn("Butler Library building", answer.message)
        self.assertIn("Lehman Library", answer.message)
        self.assertNotIn("unknown-provider-text", answer.message)
        self.assertTrue(answer.citations[0].url.endswith("/locations/"))

    async def test_named_access_paths_and_overnight_hours(self):
        def reply(request):
            slug = request.url.path.rsplit("/", 1)[-1]
            self.assertEqual(request.url.params["date"], "2026-12-11")
            ranges = {"butler-24": ("11:00", "11:00"), "butler": ("09:00", "21:00"), "lehman": ("09:00", "03:00")}
            start, end = ranges[slug]
            return httpx.Response(200, json={"data": {slug: [{
                "date": "2026-12-11", "open_time": start, "close_time": end, "closed": False, "tbd": False,
            }]}})

        for question, text, slug in (
            ("What are Butler Library hours tomorrow?", "open for 24 hours", "butler-24"),
            ("What are Butler circulation hours on 2026-12-11?", "to 9:00 PM ET", "butler"),
            ("What time does Lehman library close tomorrow?", "3:00 AM the next day", "lehman"),
        ):
            with self.subTest(question=question):
                answer = await library_hours_answer(question, today=self.today, transport=httpx.MockTransport(reply))
                self.assertIn(text, answer.message)
                self.assertTrue(answer.citations[0].url.endswith(f"/locations/{slug}"))

    async def test_redirect_wrong_date_and_unconfirmed_hours_never_produce_a_guess(self):
        for response in (
            httpx.Response(302, headers={"location": "https://cas.columbia.edu/cas/login"}),
            httpx.Response(200, text="<html>challenge</html>"),
            httpx.Response(200, json={"data": {"butler-24": [{"date": "2026-12-09", "closed": False}]}}),
            httpx.Response(200, json={"data": {"butler-24": [{"date": "2026-12-10", "tbd": True}]}}),
        ):
            seen = []
            def reply(request):
                seen.append(request.url.host)
                return response
            answer = await library_hours_answer("Butler Library hours today?", today=self.today,
                                                transport=httpx.MockTransport(reply))
            self.assertIn("couldn’t verify", answer.message)
            self.assertEqual(seen, ["hours.library.columbia.edu"])

    async def test_allowlist_rejects_arbitrary_library_paths(self):
        self.assertFalse(library_hours_question("Which library science courses are open?"))
        async with httpx.AsyncClient() as client:
            with self.assertRaises(ValueError):
                await public_evidence_get(client, "https://hours.library.columbia.edu/api/v1/locations/private")


class LibraryHoursChat(unittest.TestCase):
    def test_chat_routes_public_hours_without_openai_or_a_schedule(self):
        app = create_app(router=ChatRouter(model="unused"))
        self.addCleanup(app.state.store.close)
        owner = uuid4()
        app.dependency_overrides[identity] = lambda: owner

        def reply(request):
            self.assertEqual(request.url.path, "/api/v1/locations/lehman")
            day = request.url.params["date"]
            return httpx.Response(200, json={"data": {"lehman": [{"date": day, "closed": True, "tbd": False}]}})

        async def hours(question, *, today):
            return await library_hours_answer(question, today=today, transport=httpx.MockTransport(reply))

        with TestClient(app) as client, patch("planner.api.library_hours_answer", side_effect=hours), \
                patch("planner.chat.Runner.run", new_callable=AsyncMock) as model:
            answer = client.post("/v1/chat/messages", json={
                "message": "What are Lehman Library hours tomorrow?", "client_message_id": str(uuid4()),
            })
            model.assert_not_awaited()
            self.assertEqual(answer.status_code, 200, answer.text)
            result = answer.json()["result"]
            self.assertIn("is listed as closed", result["message"])
            self.assertTrue(result["citations"][0]["url"].endswith("/locations/lehman"))
            self.assertIsNone(client.get("/v1/plans/selected").json())
