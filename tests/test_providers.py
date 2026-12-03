import asyncio
from base64 import urlsafe_b64decode
from hashlib import sha256
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlparse
from pathlib import Path
from tempfile import TemporaryDirectory
import json
from uuid import uuid4

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
import httpx
import unittest

from planner.api import create_app, identity
from planner.calendar import GoogleCalendar, SCOPE, TOKEN_URL, FREEBUSY_URL
from planner.chat import ChatRouter
from planner.directory import DIRECTORY_URL, directory_rows, merge_directory
from planner.schema import EmailDraft, PlanInput
from planner.sources import BULLETIN, PROGRAM, LivePlanner, bulletin_sections, meetings_for, prerequisites
from bs4 import BeautifulSoup
from planner.storage import SQLiteStore
from planner.workflow import PlanningWorkflow, matches_interest


def course(index, day):
    return f"""
    <div class="courseblock">
      <p class="courseblocktitle">COMS W100{index} Sample course. 3.00 points.</p>
      <p class="courseblockdesc">An introductory course.</p>
      <table class="scheduletbl">
        <tr><td class="desc_sched_header" colspan="6">Fall 2026: COMS W100{index}</td></tr>
        <tr><td>COMS 100{index}</td><td>001/0000{index}</td><td>M 9:00am - 9:50am</td><td>Wrong Term</td><td>3</td><td>1/20</td></tr>
        <tr><td class="desc_sched_header" colspan="6">Spring 2027: COMS W100{index}</td></tr>
        <tr><td>COMS 100{index}</td><td>001/1000{index}</td><td>{day} 9:00am - 9:50am<br/>Room</td><td>Example Instructor</td><td>3</td><td>1/20</td></tr>
      </table>
    </div>
    """


class Sources(unittest.TestCase):
    def test_blank_catalog_does_not_waive_ai_preparation(self):
        block = BeautifulSoup("<div></div>", "html.parser").div
        self.assertIsNone(prerequisites(block, "COMS W4995"))
        options = prerequisites(block, "COMS W4721")
        self.assertFalse(any(set(option) <= {"COMS W3134", "MATH UN1101"} for option in options))
        self.assertIn(["MATH UN2015"], options)
        section = list(bulletin_sections(course(1, "M"), PROGRAM, "2027-spring"))[0]
        section = section.model_copy(update={"title": "Artificial Intelligence"})
        self.assertTrue(matches_interest(section, "AI"))
        self.assertFalse(matches_interest(section, "machine learning"))

    def test_lecture_description_in_sibling_can_verify_intro_has_no_prerequisites(self):
        html = course(4, "M").replace("<p class=\"courseblockdesc\">An introductory course.</p>",
                                     '<p class="courseblockdesc"></p>'
                                     '<p class="closed">Assumes no prior programming background.</p>')
        section, = bulletin_sections(html, PROGRAM, "2027-spring")
        self.assertEqual(section.prerequisites, [])
        unknown, = bulletin_sections(html.replace("Assumes no prior programming background.", "A course."),
                                     PROGRAM, "2027-spring")
        self.assertIsNone(unknown.prerequisites)

    def test_term_boundaries_and_recess(self):
        sections = list(bulletin_sections(course(1, "M"), PROGRAM, "2027-spring"))
        self.assertEqual([record.id for record in sections], ["2027-spring:10001"])
        days = [meeting.start.date().isoformat() for meeting in sections[0].meetings]
        self.assertEqual(days[0], "2027-01-25")
        self.assertNotIn("2027-03-15", days)
        self.assertEqual(days[-1], "2027-05-03")

    def test_directory_falls_back_on_auth_redirect_and_normalizes_meetings(self):
        row = {"Term": "20271", "Course": "COMS1001W001", "CallNumber": "10001",
               "EnrollmentStatus": "O", "TypeCode": "LC", "NumFixedUnits": "030",
               "Instructor1Name": "INSTRUCTOR, EXAMPLE", "Meets1": "TR     11:40A-12:55PCHA CHANDLER"}
        section = list(bulletin_sections(course(1, "M"), PROGRAM, "2027-spring"))[0]
        async def simulate():
            async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda req: httpx.Response(302, headers={"location": "https://cas.columbia.edu/cas/login"})
            )) as client:
                return await directory_rows(client, "2027-spring")
        with TemporaryDirectory() as directory:
            path = Path(directory) / "backup.json"
            path.write_text(json.dumps([row, dict(row, Term="20263")]))
            with patch.dict("os.environ", {"PLANNER_DIRECTORY_BACKUP": str(path)}):
                rows, method, observed = asyncio.run(simulate())
        self.assertEqual(method, "local_backup")
        self.assertIsNotNone(observed)
        self.assertEqual(rows, [row])
        updated = merge_directory([section], rows, "2027-spring", meetings_for)[0]
        self.assertEqual(updated.credits, 3)
        self.assertEqual(updated.meetings[0].start.isoformat(), "2027-01-19T11:40:00-05:00")
        self.assertEqual({meeting.start.weekday() for meeting in updated.meetings}, {1, 3})

    def test_directory_live_json_is_preferred(self):
        async def simulate():
            async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda req: httpx.Response(200, json=[{"Term": "20271"}, {"Term": "20263"}])
            )) as client:
                return await directory_rows(client, "2027-spring")
        rows, method, _ = asyncio.run(simulate())
        self.assertEqual(method, "live_api")
        self.assertEqual(rows, [{"Term": "20271"}])

    def test_directory_adds_a_section_when_only_the_bulletin_description_exists(self):
        templates = {}
        html = """<div class="courseblock">
            <p class="courseblocktitle">MATH UN2015 Linear Algebra and Probability. 4 points.</p>
            <p class="courseblockdesc">An undergraduate mathematics course.</p>
        </div>"""
        term = "2027-spring"
        self.assertEqual(list(bulletin_sections(html, PROGRAM, term, course_templates=templates)), [])
        row = {"Term": "20271", "Course": "MATH2015W001", "DivisionCode": "IF", "CallNumber": "10026", "TypeCode": "LC",
               "EnrollmentStatus": "O", "NumFixedUnits": "040", "Meets1": "TR 11:40A-12:55P"}
        added, = merge_directory([], [row], term, meetings_for, templates=templates)
        self.assertEqual((added.course_id, added.status, added.credits), ("MATH UN2015", "open", 4))
        self.assertEqual(added.prerequisites, [])
        self.assertEqual(merge_directory([], [dict(row, DivisionCode="GS")], term, meetings_for, templates=templates), [])
        self.assertEqual(merge_directory([], [dict(row, Term="20273")], term, meetings_for, templates=templates), [])
        full, = merge_directory([], [dict(row, NumEnrolled="025", MaxSize="025")],
                                 term, meetings_for, templates=templates)
        self.assertEqual(full.status, "closed")
        stale, = merge_directory([full], [row], term, meetings_for, templates=templates, live=False)
        self.assertEqual(stale.status, "closed")

    def test_registration_distinguishes_advance_and_last_add(self):
        with TestClient(create_app(router=ChatRouter(model=""))) as client:
            response = client.get("/v1/registration/2027-spring").json()
        self.assertEqual(response["advance_registration_start"], "2026-11-16")
        self.assertEqual(response["advance_registration_end"], "2026-11-25")
        self.assertEqual(response["change_of_program_deadline"], "2027-01-29")

    def test_live_teacher_enriches_only_validated_sections_with_matched_reviews(self):
        courses = {f"COMS W100{i}": i for i in range(1, 5)}
        pages = "".join(course(i, day) for i, day in enumerate(("M", "T", "W", "Th"), 1))

        def respond(request):
            url = str(request.url)
            path = request.url.path
            if url.startswith(DIRECTORY_URL):
                return httpx.Response(302, headers={"location": "https://cas.columbia.edu/cas/login"})
            if url == PROGRAM:
                return httpx.Response(200, text="""<h3>Computer Science Core</h3>
                    <table><tr><td class="codecol">COMS W1001</td></tr></table>""")
            if url == f"{BULLETIN}/computer-science/":
                return httpx.Response(200, text=pages)
            if url.startswith(BULLETIN) or "bulletin.columbia.edu/columbia-college/" in url:
                return httpx.Response(200, text="<html></html>")
            if path == "/api/course/search":
                code = request.url.params["queryString"]
                return httpx.Response(200, json=[{"course_header": {"course_code": code, "course_id": courses[code]}}])
            person = {"first_name": "Example", "last_name": "Instructor", "professor_id": 1}
            if path == "/api/professor/search":
                return httpx.Response(200, json=[{"professor_header": person}])
            index = int(path.rsplit("/", 1)[-1])
            review = {"course_header": {"course_code": f"COMS W100{index}", "course_id": index},
                      "review_id": 12 + index, "professor_header": person,
                      "rating": 4, "content": "Background. " * 20 + "Clear lectures.", "workload": "heavy workload"}
            return httpx.Response(200, json={"reviews": [
                review, {**review, "review_id": 100, "professor_header": {"professor_id": 2}},
            ]})

        inputs = PlanInput.model_validate({"term": "2027-spring", "profile": {
            "major": "SEAS-CS-BS", "year": 3, "completed_courses": [], "graduation_term": "2028-spring",
            "min_credits": 12, "max_credits": 12, "preferred_courses": ["COMS W1001", "COMS W1002"],
        }, "workload_target": 4})
        planner = LivePlanner(PlanningWorkflow(), [], transport=httpx.MockTransport(respond))
        with patch.dict("os.environ", {"PLANNER_DIRECTORY_BACKUP": "/nonexistent/test-backup.json"}):
            result, snapshot = asyncio.run(planner.plan(inputs))
        self.assertEqual(result.type, "schedule_result")
        self.assertFalse(result.demo)
        self.assertEqual(len(snapshot.reviews), 4)
        self.assertTrue(all(r.teaching_styles == ["clear explanations"] for r in snapshot.reviews))
        self.assertTrue(all(r.provider_instructor_name == "Example Instructor" for r in snapshot.reviews))
        self.assertAlmostEqual(result.recommended.components["instructor_fit"], .8)
        self.assertEqual(result.recommended.components["workload_balance"], 1.0)
        self.assertEqual(result.recommended.components["preference_match"], 1.0)


class Google(unittest.TestCase):
    def test_calendar_consent_encrypts_refresh_and_only_fetches_busy_intervals(self):
        store = SQLiteStore(":memory:")
        token_calls = []

        def respond(request):
            if str(request.url) == TOKEN_URL:
                values = parse_qs(request.content.decode())
                token_calls.append(values)
                return httpx.Response(200, json={
                    "scope": SCOPE, "refresh_token": "fake-refresh", "access_token": "fake-access",
                })
            self.assertEqual(str(request.url), FREEBUSY_URL)
            self.assertEqual(request.headers["Authorization"], "Bearer fake-access")
            return httpx.Response(200, json={"calendars": {"primary": {"busy": [
                {"start": "2027-01-19T09:00:00-05:00", "end": "2027-01-19T10:00:00-05:00"},
            ]}}})

        with patch.dict("os.environ", {
            "GOOGLE_CALENDAR_CLIENT_ID": "test-client",
            "GOOGLE_CALENDAR_CLIENT_SECRET": "test-secret",
            "GOOGLE_CALENDAR_REDIRECT_URI": "http://localhost/v1/calendar/callback",
            "PLANNER_TOKEN_ENCRYPTION_KEY": Fernet.generate_key().decode(),
        }):
            calendar = GoogleCalendar(store, httpx.MockTransport(respond))
        owner = uuid4()
        query = parse_qs(urlparse(calendar.connect(owner)).query)
        state = query["state"][0]
        self.assertEqual(query["scope"], [SCOPE])
        asyncio.run(calendar.callback(state, "test-code"))
        saved = store.get("calendar_connections", owner, "calendar")
        self.assertNotEqual(saved["refresh_token"], "fake-refresh")
        self.assertEqual(len(asyncio.run(calendar.busy(owner, "2027-spring", ["primary"]))), 1)
        self.assertEqual(token_calls[0]["grant_type"], ["authorization_code"])
        self.assertEqual(token_calls[1]["grant_type"], ["refresh_token"])
        store.close()

    def test_only_approved_exact_mail_is_sent_once(self):
        api = create_app(router=ChatRouter(model=""))
        owner = uuid4()
        api.dependency_overrides[identity] = lambda: owner
        digest = sha256(b"preview").hexdigest()
        draft = EmailDraft(id=uuid4(), to=["ta@example.com"], approval_digest=digest,
                           content={"subject": "Office hours", "body": "Could we meet later?"})
        api.state.store.put("email_drafts", owner, draft.id, draft)
        endpoint = f"/v1/email-drafts/{draft.id}/approve"
        with TestClient(api) as client, patch(
            "planner.api.GoogleOAuth.access_token", new_callable=AsyncMock, return_value="test-access"
        ), patch("planner.api.send_approved", new_callable=AsyncMock, return_value="provider-001") as send:
            self.assertEqual(client.post(endpoint, json={"approval_digest": "0" * 64}).status_code, 409)
            send.assert_not_awaited()
            approved = client.post(endpoint, json={"approval_digest": digest})
            self.assertEqual(approved.json()["status"], "sent")
            self.assertEqual(client.post(endpoint, json={"approval_digest": digest}).json()["status"], "sent")
            send.assert_awaited_once()
            self.assertEqual(send.await_args.args[-1].content, draft.content)
        api.state.store.close()
