import asyncio
from base64 import urlsafe_b64decode
from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlparse
from pathlib import Path
from tempfile import TemporaryDirectory
import json
from uuid import uuid4
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
import httpx
import unittest

from planner.api import create_app, identity
from planner.calendar import (EVENTS_URL, FREEBUSY_URL, GMAIL_SCOPE, SCOPE, TOKEN_URL, WRITE_SCOPE,
                              CalendarUnavailable, GoogleCalendar, add_schedule_events, availability_request, remove_schedule_events,
                              schedule_event_part, schedule_event_preview, section_events)
from planner.chat import ChatRouter
from planner.directory import DIRECTORY_URL, directory_rows, merge_directory
from planner.fixture import demo_snapshot
from planner.mail import SEND_URL, send_approved
from planner.schema import EmailDraft, Interval, PlanInput
from planner.sources import BULLETIN, PROGRAM, LivePlanner, bulletin_sections, meetings_for, prerequisites
from bs4 import BeautifulSoup
from planner.storage import PlanRecord, SQLiteStore
from planner.workflow import PlanningWorkflow, matches_interest
from test_planner import request as plan_request


class CalendarChat(unittest.TestCase):
    def test_named_week_queries_primary_busy_blocks_and_returns_free_windows(self):
        app = create_app(router=ChatRouter(model=""))
        self.addCleanup(app.state.store.close)
        owner = uuid4()
        app.dependency_overrides[identity] = lambda: owner
        ny = ZoneInfo("America/New_York")
        start = datetime(2027, 1, 1, tzinfo=ny)
        mock_busy = AsyncMock(return_value=[
            Interval(start=start + timedelta(hours=10), end=start + timedelta(hours=13)),
            Interval(start=start + timedelta(hours=11), end=start + timedelta(hours=14)),
        ])
        with TestClient(app) as client, patch.object(GoogleCalendar, "busy_between", mock_busy):
            reply = client.post("/v1/chat/messages", json={
                "message": "What times am I free first week of January 2027?", "client_message_id": str(uuid4()),
            })
        self.assertEqual(reply.status_code, 200, reply.text)
        message = reply.json()["result"]["message"]
        self.assertIn("Free windows on your primary Google Calendar for Jan 1–Jan 7, 2027", message)
        self.assertIn("to 10:00 AM", message)
        self.assertIn("at 2:00 PM to", message)
        self.assertNotIn("1:00 PM", message)
        mock_busy.assert_awaited_once_with(owner, start, start + timedelta(days=7), ["primary"])
        self.assertEqual(availability_request("When am I free the first week in January?", date(2026, 12, 6)),
                         (True, date(2027, 1, 1), date(2027, 1, 8)))
        self.assertIsNone(availability_request("When am I free from classes?", date(2026, 12, 6)))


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

    def test_advanced_cs_catalog_prose_requires_the_stated_preparation(self):
        cases = (
            ("COMS W4232", "see notes re: points COMS W4231", ["COMS W4231"]),
            ("COMS W4261", '<a class="bubblelink">COMS W3261</a> OR <a class="bubblelink">CSOR W4231</a>; '
             "Comfort with basic discrete math and probability.", ["CSOR W4231", "COMS W3203", "STAT GU4001"]),
            ("COMS W3770", "(MATH UN2010 or MATH UN2015) and (MATH UN1201 or APMA E2000) and "
             "(STAT UN1201 or MATH UN2015) Familiarity with mathematical proof writing",
             ["MATH UN2015", "APMA E2000", "COMS W3203"]),
            ("COMS W4774", "COMS W4771 Background in probability and statistics, linear algebra, "
             "and multivariate calculus. Ability to program and familiarity with basic algorithm design.",
             ["COMS W4771", "COMS W3134", "CSOR W4231", "APMA E2000", "MATH UN2015"]),
        )
        for code, description, completed in cases:
            with self.subTest(code=code):
                block = BeautifulSoup(f'<div><span class="prereq">Prerequisites: {description}</span></div>',
                                      "html.parser").div
                options = prerequisites(block, code)
                self.assertTrue(any(set(option) <= set(completed) for option in options))
                for course in completed:
                    self.assertFalse(any(set(option) <= set(completed) - {course} for option in options))

    def test_astronomy_checks_required_preparation_without_requiring_a_suggested_lab(self):
        block = BeautifulSoup(
            '<div><span class="prereq">Prerequisites: Recommended preparation: high school algebra.</span>'
            '<span class="coreq">Corequisites: Suggested parallel laboratory course: ASTR C1904.</span></div>',
            "html.parser",
        ).div
        self.assertEqual(prerequisites(block, "ASTR BC1754"), [])
        block.select_one(".coreq").string = "Corequisites: ASTR UN1904."
        self.assertIsNone(prerequisites(block, "ASTR BC1754"))
        block = BeautifulSoup(
            '<div><span class="prereq">Prerequisites: One year of calculus-based physics.</span></div>', "html.parser",
        ).div
        options = prerequisites(block, "ASTR UN3105")
        self.assertIn(["PHYS UN1401", "PHYS UN1402"], options)
        self.assertIn(["PHYS UN1601", "PHYS UN1602"], options)
        self.assertFalse(any(set(option) <= {"PHYS UN1401", "PHYS UN1602"} for option in options))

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
        self.assertEqual({meeting.location for meeting in updated.meetings}, {"CHA CHANDLER"})

    def test_directory_consolidates_duplicate_times_and_keeps_the_published_room(self):
        term = "2027-spring"
        section = list(bulletin_sections(course(1, "F"), PROGRAM, term))[0]
        row = {"Term": "20271", "Course": "COMS1001W001", "CallNumber": "10001",
               "EnrollmentStatus": "O", "TypeCode": "LC", "NumFixedUnits": "030",
               "Meets1": "F 09:00A-05:00PBTBA RTBA", "Meets2": "F 09:00A-05:00PMUD SEELEY W. MU633"}
        [updated] = merge_directory([section], [row], term, meetings_for)
        slots = [(meeting.start, meeting.end) for meeting in updated.meetings]
        self.assertEqual(len(slots), len(set(slots)))
        self.assertEqual({meeting.location for meeting in updated.meetings}, {"MUD SEELEY W. MU633"})

    def test_calendar_preview_includes_instructor_and_meeting_location(self):
        section = list(bulletin_sections(course(1, "M"), PROGRAM, "2027-spring"))[0]
        self.assertEqual(section.meetings[0].location, "Room")
        result = PlanningWorkflow().run(plan_request(), demo_snapshot()).model_copy(update={"demo": False})
        candidate = result.recommended.candidate.model_copy(update={"sections": [section]})
        recommended = result.recommended.model_copy(update={"candidate": candidate})
        result = result.model_copy(update={"recommended": recommended})
        events, _ = schedule_event_preview(uuid4(), result)
        self.assertEqual(events[0]["description"], "Instructor: Example Instructor")
        self.assertEqual(events[0]["location"], "Room")
        old_section = section.model_copy(update={"meetings": [meeting.model_copy(update={"location": None})
                                                              for meeting in section.meetings]})
        old_candidate = candidate.model_copy(update={"sections": [old_section]})
        old_result = result.model_copy(update={"recommended": recommended.model_copy(update={"candidate": old_candidate})})
        row = {"Term": "20271", "Course": "COMS1001W001", "CallNumber": "10001",
               "EnrollmentStatus": "O", "TypeCode": "LC", "NumFixedUnits": "030",
               "Instructor1Name": "Example Instructor", "Meets1": "M 09:00A-09:50ANWC 501"}
        recovered, _ = schedule_event_preview(uuid4(), old_result, [row])
        self.assertEqual(recovered[0]["location"], "NWC 501")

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
        courses = {f"COMS W100{i}": i for i in range(1, 6)}
        pages = "".join(course(i, day) for i, day in enumerate(("M", "T", "W", "Th", "F"), 1))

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
            "min_credits": 12, "max_credits": 15, "preferred_courses": ["COMS W1001", "COMS W1002"],
        }, "workload_target": 5})
        planner = LivePlanner(PlanningWorkflow(), [], transport=httpx.MockTransport(respond))
        with patch.dict("os.environ", {"PLANNER_DIRECTORY_BACKUP": "/nonexistent/test-backup.json"}):
            result, snapshot = asyncio.run(planner.plan(inputs))
        self.assertEqual(result.type, "schedule_result")
        self.assertFalse(result.demo)
        self.assertEqual(len(snapshot.reviews), 5)
        self.assertTrue(all(r.teaching_styles == ["clear explanations"] for r in snapshot.reviews))
        self.assertTrue(all(r.provider_instructor_name == "Example Instructor" for r in snapshot.reviews))
        self.assertAlmostEqual(result.recommended.components["instructor_fit"], .8)
        self.assertEqual(result.recommended.components["workload_balance"], 1.0)
        self.assertEqual(result.recommended.components["preference_match"], 1.0)


class Google(unittest.TestCase):
    def test_export_parts_retry_and_fill_existing_details(self):
        events = [{"id": str(index), "description": "Instructor: Example", "location": "Room 1"}
                  for index in range(5)]
        first, second = (schedule_event_part(events, part) for part in (1, 2))
        self.assertEqual(([item["id"] for item in first], [item["id"] for item in second]),
                         (["0", "1", "2"], ["3", "4"]))
        calls = []
        attempts = 0

        def respond(request):
            nonlocal attempts
            calls.append(request.method)
            if request.method == "POST":
                attempts += 1
                if attempts == 1:
                    return httpx.Response(429, json={"error": {"errors": [{"reason": "rateLimitExceeded"}]}})
                return httpx.Response(409)
            self.assertTrue(str(request.url).startswith(EVENTS_URL))
            if request.method == "GET":
                return httpx.Response(200, json={"description": "Student note"})
            self.assertEqual(request.method, "PATCH")
            self.assertEqual(json.loads(request.content), {
                "description": "Student note\nInstructor: Example", "location": "Room 1"
            })
            return httpx.Response(200, json={})

        class Service:
            transport = httpx.MockTransport(respond)

            async def access_token(self, client, user):
                return "token"

        self.assertEqual(asyncio.run(add_schedule_events(Service(), "student", events[:1])),
                         {"added": 0, "already_added": 1, "failed": 0})
        self.assertEqual(calls, ["POST", "POST", "GET", "PATCH"])

    def test_missing_only_export_skips_existing_and_cancelled_and_pauses_on_quota(self):
        snapshot = demo_snapshot()
        events = section_events("student", snapshot.sections[:4])
        existing, cancelled, first_missing, next_missing = (event["id"] for event in events)
        writes = []
        paused = True

        def respond(request):
            if request.method == "GET":
                self.assertEqual(request.url.params["fields"], "nextPageToken,items(id,status)")
                self.assertEqual(request.url.params["showDeleted"], "true")
                return httpx.Response(200, json={"items": [
                    {"id": existing, "status": "confirmed"},
                    {"id": cancelled, "status": "cancelled"},
                    *([{"id": first_missing, "status": "confirmed"}] if not paused else []),
                ]})
            writes.append(json.loads(request.content)["id"])
            if paused:
                return httpx.Response(403, headers={"Retry-After": "15"},
                                      json={"error": {"errors": [{"reason": "quotaExceeded"}]}})
            return httpx.Response(200, json={})

        class Service:
            transport = httpx.MockTransport(respond)

            async def access_token(self, client, user):
                return "token"

        first = asyncio.run(add_schedule_events(Service(), "student", events, missing_only=True))
        self.assertEqual(writes, [first_missing])
        self.assertTrue(first["rate_limited"])
        self.assertEqual(first["failed_event_ids"], [first_missing, next_missing])
        self.assertEqual(first["kept_removed"], 1)
        paused = False
        final = asyncio.run(add_schedule_events(Service(), "student", events, missing_only=True))
        self.assertEqual(writes, [first_missing, next_missing])
        self.assertEqual(final["added"], 1)
        self.assertEqual(final["already_added"], 2)
        self.assertEqual(final["kept_removed"], 1)
        self.assertEqual(final["failed_event_ids"], [])

    def test_shared_web_client_uses_distinct_scopes_and_one_time_callback_states(self):
        env = {"GOOGLE_CALENDAR_CLIENT_ID": "test-id", "GOOGLE_CALENDAR_CLIENT_SECRET": "test-secret",
               "GOOGLE_CALENDAR_REDIRECT_URI": "https://planner.test/v1/calendar/callback",
               "PLANNER_TOKEN_ENCRYPTION_KEY": Fernet.generate_key().decode()}
        with patch.dict("os.environ", env, clear=True):
            app = create_app(router=ChatRouter(model=""))
        self.addCleanup(app.state.store.close)
        owner = uuid4()
        app.dependency_overrides[identity] = lambda: owner

        async def token(service, client, **data):
            self.assertEqual(data["redirect_uri"], env["GOOGLE_CALENDAR_REDIRECT_URI"])
            return {"scope": " ".join(service.scopes), "refresh_token": "synthetic-refresh"}

        with TestClient(app) as client, patch("planner.calendar.GoogleOAuth.token", new=token):
            for path, service, scope in (("calendar/write", "calendar_write", f"{WRITE_SCOPE} {SCOPE}"),
                                         ("calendar", "calendar", SCOPE), ("gmail", "gmail", GMAIL_SCOPE)):
                response = client.get(f"/v1/{path}/connect")
                self.assertEqual(response.status_code, 200, response.text)
                params = parse_qs(urlparse(response.json()["authorization_url"]).query)
                self.assertEqual(params["scope"], [scope])
                callback = {"state": params["state"][0], "code": "synthetic-code"}
                result = client.get("/v1/calendar/callback", params=callback, follow_redirects=False)
                self.assertEqual(result.headers["location"], f"/?connected={service}")
                saved = app.state.store.get("calendar_connections", owner, service)
                self.assertNotEqual(saved["refresh_token"], "synthetic-refresh")
                if service == "calendar_write":
                    self.assertEqual(app.state.store.get("calendar_connections", owner, "calendar"), saved)
                    self.assertTrue(client.get("/v1/connections").json()["calendar"])
                self.assertEqual(client.get("/v1/calendar/callback", params=callback).status_code, 400)
            client.delete("/v1/calendar/write/connection")
            self.assertTrue(client.get("/v1/connections").json()["calendar"])

    def test_chat_calendar_typo_opens_preview_and_write_requires_approval(self):
        snapshot = demo_snapshot()
        app = create_app(snapshot=snapshot, router=ChatRouter(model="test-model"), cloud_students=True)
        self.addCleanup(app.state.store.close)
        owner = uuid4()
        app.dependency_overrides[identity] = lambda: owner
        inputs = plan_request()
        selected = PlanningWorkflow().run(inputs, snapshot).model_copy(update={"demo": False})
        app.state.store.put("plans", owner, selected.plan_id,
                            PlanRecord(result=selected, selected=selected, inputs=inputs, snapshot=snapshot))
        client = TestClient(app)
        with patch("planner.chat.Runner.run", new_callable=AsyncMock) as model, patch(
            "planner.api.add_schedule_events", new_callable=AsyncMock,
            return_value={"added": 1, "already_added": 0, "failed": 0},
        ) as write:
            reply = client.post("/v1/chat/messages", json={"message": "add to google calendaer",
                                "client_message_id": str(uuid4())})
            self.assertEqual(reply.status_code, 200, reply.text)
            self.assertEqual(reply.json()["result"]["calendar_plan_id"], str(selected.plan_id))
            model.assert_not_awaited()
            path = f"/v1/plans/{selected.plan_id}/calendar-export"
            preview = client.get(path).json()
            self.assertTrue(preview["events"])
            self.assertEqual(client.post(path + "?part=1", json={"approval_digest": "0" * 64}).status_code, 409)
            write.assert_not_awaited()
            self.assertEqual(client.post(path + "?part=1", json={"approval_digest": preview["approval_digest"]}).status_code, 200)
            self.assertEqual(client.post(path + "?part=2", json={"approval_digest": preview["approval_digest"]}).status_code, 200)
            self.assertEqual(write.await_count, 2)
            self.assertFalse({event["id"] for event in write.await_args_list[0].args[2]} &
                             {event["id"] for event in write.await_args_list[1].args[2]})
            event_id = preview["events"][0]["id"]
            payload = {"approval_digest": preview["approval_digest"], "event_ids": [event_id]}
            bad_ids = {"approval_digest": preview["approval_digest"], "event_ids": ["a" * 64]}
            self.assertEqual(client.post(path, json=bad_ids).status_code, 422)
            self.assertEqual(client.post(path, json={**payload, "event_ids": [event_id] * 2}).status_code, 422)
            self.assertEqual(client.post(path, json=payload).status_code, 200)
            self.assertEqual(write.await_count, 3)
            self.assertEqual([event["id"] for event in write.await_args.args[2]], [event_id])
            self.assertTrue(write.await_args.kwargs["missing_only"])
            app.state.store.put("calendar_connections", owner, "calendar_write", {"refresh_token": "test"})
            with patch("planner.api.inspect_schedule_events", new_callable=AsyncMock,
                       return_value={event_id: "cancelled"}):
                inspected = client.get(path + "?inspect=true").json()
                self.assertEqual(inspected["kept_removed"], 1)
                self.assertNotIn(event_id, inspected["missing_event_ids"])
                self.assertEqual(inspected["approval_digest"], payload["approval_digest"])
                self.assertEqual(write.await_count, 3)

    def test_chat_planning_uses_calendar_when_available_and_continues_without_it(self):
        snapshot = demo_snapshot()
        section = snapshot.sections[5]
        section.meetings = meetings_for(["TTh 11:40am - 12:55pm"], snapshot.term)
        conflict = meetings_for(["T 11:30am - 1:00pm"], snapshot.term)[1:]
        app = create_app(snapshot=snapshot, router=ChatRouter(model=""))
        self.addCleanup(app.state.store.close)
        owner = uuid4()
        app.dependency_overrides[identity] = lambda: owner

        with TestClient(app) as client, patch.object(
            GoogleCalendar, "busy", new_callable=AsyncMock, return_value=conflict,
        ) as busy:
            profile = client.put("/v1/profile", json={
                "school": "SEAS", "major": "Computer Science", "term": snapshot.term,
                "graduation_term": "2028-spring", "year": 3, "max_credits": 12,
            })
            self.assertEqual(profile.status_code, 200)

            def ask(message, **kwargs):
                reply = client.post("/v1/chat/messages", json={
                    "message": message, "client_message_id": str(uuid4()), **kwargs,
                })
                self.assertEqual(reply.status_code, 200, reply.text)
                return reply.json()

            def section_ids(result):
                self.assertEqual(result["type"], "schedule_result", result)
                return {item["id"] for entry in [result["recommended"], *result["alternatives"]]
                        for item in entry["candidate"]["sections"]}

            app.state.store.put("calendar_connections", owner, "calendar_write", {"refresh_token": "export-only"})
            self.assertFalse(client.get("/v1/calendar/connection").json()["connected"])
            unchecked = ask("Plan my schedule")
            self.assertIn(section.id, section_ids(unchecked["result"]))
            busy.assert_not_awaited()

            app.state.store.put("calendar_connections", owner, "calendar", {"refresh_token": "availability"})
            self.assertTrue(client.get("/v1/calendar/connection").json()["connected"])
            response = ask("Propose a new schedule for me")
            self.assertNotIn(section.id, section_ids(response["result"]))
            busy.assert_awaited_once_with(owner, snapshot.term, ["primary"])
            revised = ask("Try another schedule", conversation_id=unchecked["conversation_id"])
            self.assertNotIn(section.id, section_ids(revised["result"]))

            busy.side_effect = CalendarUnavailable("Google Calendar availability could not be checked.")
            fallback = ask("Plan my schedule")["result"]
            for result in (fallback,
                           ask("Try another schedule", conversation_id=response["conversation_id"])["result"]):
                self.assertTrue(section_ids(result))
                self.assertTrue(any("Google Calendar availability was unavailable" in warning
                                    for warning in result["warnings"]))
            self.assertIn(section.id, section_ids(fallback))
            selected = client.post(f"/v1/plans/{fallback['plan_id']}/selection", json={
                "candidate_id": fallback["recommended"]["candidate"]["id"],
                "expected_revision": 0,
                "idempotency_key": str(uuid4()),
            })
            self.assertEqual(selected.status_code, 200, selected.text)
            self.assertEqual(busy.await_count, 5)

    def test_chat_calendar_shortcut_checks_the_current_week(self):
        app = create_app(router=ChatRouter(model=""))
        self.addCleanup(app.state.store.close)
        owner = uuid4()
        app.dependency_overrides[identity] = lambda: owner

        async def busy(user, start, end, calendars):
            self.assertEqual(user, owner)
            self.assertEqual(calendars, ["primary"])
            self.assertEqual((start.weekday(), start.hour, str(start.tzinfo)), (0, 0, "America/New_York"))
            self.assertEqual(end, start + timedelta(days=7))
            return [Interval(start=start + timedelta(days=1, hours=11, minutes=30),
                             end=start + timedelta(days=1, hours=13))]

        def ask(client):
            response = client.post("/v1/chat/messages", json={
                "message": "When am I busy on Google Calendar this week?", "client_message_id": str(uuid4()),
            })
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()["result"]["message"]

        with TestClient(app) as client:
            self.assertIn("Connect Calendar availability", ask(client))
            with patch.object(GoogleCalendar, "busy_between", side_effect=busy) as lookup:
                self.assertIn("11:30 AM to 1:00 PM", ask(client))
                lookup.assert_awaited_once()

    def test_confirmed_drop_cleans_up_only_that_course_and_can_retry(self):
        snapshot = demo_snapshot().model_copy(update={"demo": False})
        snapshot.sections[2] = snapshot.sections[2].model_copy(update={"title": "Introduction to Logic"})
        kept = [snapshot.sections[i] for i in (1, 2, 5, 6)]
        dropped = snapshot.sections[7].model_copy(update={
            "course_id": "COMS W3203", "title": "Discrete Mathematics", "instructor": "EXAMPLE, JANE",
        })
        snapshot.sections[7] = dropped
        inputs = plan_request()
        inputs.profile.max_credits = 18
        inputs.google_calendar_ids = ["primary"]
        workflow = PlanningWorkflow()
        selected = workflow.run(inputs, snapshot)
        candidate = selected.recommended.candidate.model_copy(update={"sections": [*kept, dropped], "credits": 15})
        selected.recommended = workflow.evaluation.score(
            candidate, workflow.teacher.enrich([candidate], snapshot)[candidate.id], inputs, snapshot,
        )
        app = create_app(snapshot=snapshot, router=ChatRouter(model="test-model"), cloud_students=True)
        self.addCleanup(app.state.store.close)
        owner = uuid4()
        app.dependency_overrides[identity] = lambda: owner
        app.state.store.put("plans", owner, selected.plan_id,
                            PlanRecord(result=selected, selected=selected, inputs=inputs, snapshot=snapshot))
        app.state.store.put("active_plan", owner, "current", selected.plan_id)
        app.state.store.put("calendar_connections", owner, "calendar_write", {"refresh_token": "mock"})
        expected = section_events(owner, [dropped])
        client = TestClient(app)
        query = ("I want to drop discrete math. Write me an  email to professor "
                 "and remove it from my Google Calendar.")
        with patch("planner.api.remove_schedule_events", new_callable=AsyncMock, return_value={}) as remove, \
             patch("planner.api.add_schedule_events", new_callable=AsyncMock) as add, \
             patch("planner.api.GoogleCalendar.busy", new_callable=AsyncMock) as busy:
            response = client.post("/v1/chat/messages", json={
                "message": query, "client_message_id": str(uuid4()),
            })
            self.assertEqual(response.status_code, 200, response.text)
            proposal = response.json()["result"]
            self.assertEqual(proposal["type"], "schedule_result", proposal)
            follow_up = response.json()["follow_up"]
            self.assertTrue(follow_up["show_email_composer"])
            self.assertEqual(follow_up["email_context"]["course_id"], "COMS W3203")
            self.assertEqual(follow_up["email_example"]["subject"], "Dropping COMS W3203")
            self.assertIn("Dear Professor Example", follow_up["email_example"]["body"])
            self.assertIn("I plan to drop COMS W3203", follow_up["email_example"]["body"])
            self.assertNotIn("Google Calendar", follow_up["email_example"]["body"])
            self.assertEqual(app.state.store.for_owner("email_drafts", owner), [])
            self.assertEqual({s["id"] for s in proposal["recommended"]["candidate"]["sections"]}, {s.id for s in kept})
            self.assertEqual(client.get("/v1/plans/selected").json()["plan"]["plan_id"], str(selected.plan_id))
            remove.assert_not_awaited()
            selection = {"candidate_id": proposal["recommended"]["candidate"]["id"],
                         "expected_revision": 0, "idempotency_key": str(uuid4())}
            approval = client.post(f"/v1/plans/{proposal['plan_id']}/selection", json=selection)
            self.assertEqual(approval.status_code, 200, approval.text)
            self.assertEqual(approval.json()["calendar_cleanup"], {"pending": len(expected)})
            self.assertEqual(remove.await_args.args[1:], (owner, expected))
            busy.assert_not_awaited()

            remove.return_value = {event["id"]: "removed" for event in expected}
            retry = client.post(f"/v1/plans/{proposal['plan_id']}/calendar-cleanup")
            self.assertEqual(retry.json()["calendar_cleanup"], {"removed": len(expected), "skipped": 0, "absent": 0, "pending": 0})
            self.assertEqual(client.post(f"/v1/plans/{proposal['plan_id']}/selection", json=selection).json(), retry.json())
            self.assertEqual(remove.await_count, 2)
            self.assertEqual(client.get("/v1/plans/selected").json(), retry.json())

            response = client.post("/v1/chat/messages", json={
                "message": "update my google calendar", "client_message_id": str(uuid4()),
            })
            self.assertEqual(response.json()["result"]["calendar_plan_id"], proposal["plan_id"])
            preview = client.get(f"/v1/plans/{proposal['plan_id']}/calendar-export").json()
            self.assertEqual(preview["removals"], expected)
            self.assertEqual(preview["events"], section_events(owner, kept))
            self.assertEqual(remove.await_count, 2)

            repeat = client.post("/v1/chat/messages", json={"message": query, "client_message_id": str(uuid4())}).json()
            self.assertEqual(repeat["result"]["calendar_remove_course"], dropped.course_id)
            self.assertIn("I have dropped", repeat["follow_up"]["email_purpose"])
            self.assertIn("I have dropped COMS W3203", repeat["follow_up"]["email_example"]["body"])
            route = f"/v1/plans/{proposal['plan_id']}/calendar-export"
            params = {"remove_course": dropped.course_id}
            targeted = client.get(route, params=params).json()
            self.assertEqual(targeted["events"], [])
            self.assertEqual(targeted["removals"], expected)
            preview_kept = client.get(route, params={"remove_course": kept[0].course_id})
            self.assertEqual(preview_kept.status_code, 200)
            self.assertFalse(preview_kept.json()["events"])
            self.assertTrue(preview_kept.json()["removals"])
            self.assertTrue(all(event["summary"].startswith(kept[0].course_id)
                                for event in preview_kept.json()["removals"]))
            from_chat = client.post("/v1/chat/messages", json={
                "message": f"Remove {kept[0].course_id} from my Google Calendar",
                "client_message_id": str(uuid4()),
            })
            self.assertEqual(from_chat.json()["result"]["calendar_remove_course"], kept[0].course_id)
            self.assertEqual(remove.await_count, 2)
            result = client.post(route, params=params, json={"approval_digest": targeted["approval_digest"]})
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()["removed"], len(expected))
            add.assert_not_awaited()

    def test_calendar_cleanup_preserves_edited_events_and_uses_an_etag(self):
        owner = uuid4()
        events = section_events(owner, demo_snapshot().sections[:4])
        original, edited, absent, errored = events
        deletes = []

        def respond(request):
            event_id = request.url.path.rsplit("/", 1)[-1]
            self.assertIn(event_id, {event["id"] for event in events})
            self.assertEqual(str(request.url).split("?", 1)[0], f"{EVENTS_URL}/{event_id}")
            self.assertEqual(request.headers["Authorization"], "Bearer fake-access")
            if request.method == "DELETE":
                deletes.append(event_id)
                self.assertEqual(request.headers["If-Match"], '"original"')
                self.assertEqual(request.url.params["sendUpdates"], "none")
                return httpx.Response(204)
            self.assertEqual(request.method, "GET")
            if event_id == absent["id"]:
                return httpx.Response(404)
            if event_id == errored["id"]:
                return httpx.Response(403)
            if event_id == edited["id"]:
                return httpx.Response(200, json={**edited, "summary": "Private appointment", "etag": '"edited"'})
            return httpx.Response(200, json={**original, "etag": '"original"'})

        service = GoogleCalendar(None, transport=httpx.MockTransport(respond))
        with patch.object(service, "access_token", new_callable=AsyncMock, return_value="fake-access"):
            results = asyncio.run(remove_schedule_events(service, owner, events))
        self.assertEqual(deletes, [original["id"]])
        self.assertEqual(results, {original["id"]: "removed", edited["id"]: "skipped", absent["id"]: "absent"})

    def test_calendar_consent_encrypts_refresh_and_only_fetches_busy_intervals(self):
        store = SQLiteStore(":memory:")
        token_calls = []
        windows = []

        def respond(request):
            if str(request.url) == TOKEN_URL:
                values = parse_qs(request.content.decode())
                token_calls.append(values)
                return httpx.Response(200, json={
                    "scope": SCOPE, "refresh_token": "fake-refresh", "access_token": "fake-access",
                })
            self.assertEqual(str(request.url), FREEBUSY_URL)
            self.assertEqual(request.headers["Authorization"], "Bearer fake-access")
            payload = json.loads(request.content)
            self.assertEqual(payload["items"], [{"id": "primary"}])
            start = datetime.fromisoformat(payload["timeMin"])
            end = datetime.fromisoformat(payload["timeMax"])
            if end - start > timedelta(days=29):
                return httpx.Response(400)
            windows.append((start, end))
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
        self.assertEqual(len(token_calls), 2)
        ordered = sorted(windows)
        self.assertEqual(len(ordered), 4)
        self.assertEqual(ordered[0][0].isoformat(), "2027-01-19T05:00:00+00:00")
        self.assertEqual(ordered[-1][1].isoformat(), "2027-05-04T04:00:00+00:00")
        self.assertTrue(all(first[1] == second[0] for first, second in zip(ordered, ordered[1:])))
        store.close()

    def test_gmail_rejection_keeps_exact_draft_retryable(self):
        app = create_app(router=ChatRouter(model=""))
        self.addCleanup(app.state.store.close)
        owner = uuid4()
        app.dependency_overrides[identity] = lambda: owner
        states = iter([
            (403, {"error": {"details": [{"reason": "SERVICE_DISABLED"}]}}),
            (200, {"id": "accepted-message"}),
        ])

        async def send(client, token, draft):
            def respond(request):
                self.assertEqual(str(request.url), SEND_URL)
                raw = urlsafe_b64decode(json.loads(request.content)["raw"])
                self.assertIn(b"Subject: Mail test", raw)
                status, content = next(states)
                return httpx.Response(status, json=content)

            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as provider:
                return await send_approved(provider, token, draft)

        with TestClient(app) as client, patch(
            "planner.api.GoogleOAuth.access_token", new_callable=AsyncMock, return_value="test-access",
        ), patch("planner.api.send_approved", side_effect=send) as provider:
            draft = client.post("/v1/email-drafts", json={
                "to": ["student@example.com"], "content": {"subject": "Mail test", "body": "Test body"},
            }).json()
            route = f"/v1/email-drafts/{draft['id']}/approve"
            payload = {"approval_digest": draft["approval_digest"]}
            blocked = client.post(route, json=payload).json()
            self.assertEqual((blocked["status"], blocked["send_error"]), ("draft", "api_disabled"))
            self.assertEqual(blocked["content"], draft["content"])
            sent = client.post(route, json=payload).json()
            self.assertEqual((sent["status"], sent["send_error"]), ("sent", None))
            self.assertEqual(client.post(route, json=payload).json(), sent)
            self.assertEqual(provider.await_count, 2)

    def test_gmail_timeout_requires_sent_folder_check_before_retry(self):
        app = create_app(router=ChatRouter(model=""))
        self.addCleanup(app.state.store.close)
        owner = uuid4()
        app.dependency_overrides[identity] = lambda: owner
        with TestClient(app) as client, patch(
            "planner.api.GoogleOAuth.access_token", new_callable=AsyncMock, return_value="test-access",
        ), patch("planner.api.send_approved", side_effect=httpx.ReadTimeout("test timeout")) as provider:
            draft = client.post("/v1/email-drafts", json={
                "to": ["student@example.com"], "content": {"subject": "Mail test", "body": "Test body"},
            }).json()
            route = f"/v1/email-drafts/{draft['id']}/approve"
            payload = {"approval_digest": draft["approval_digest"]}
            uncertain = client.post(route, json=payload).json()
            self.assertEqual((uncertain["status"], uncertain["send_error"]), ("delivery_unknown", None))
            self.assertEqual(client.post(route, json=payload).json(), uncertain)
            provider.assert_awaited_once()

    def test_only_approved_exact_mail_is_sent_once(self):
        api = create_app(router=ChatRouter(model=""))
        owner = uuid4()
        api.dependency_overrides[identity] = lambda: owner
        with TestClient(api) as client, patch(
            "planner.api.GoogleOAuth.access_token", new_callable=AsyncMock, return_value="test-access"
        ), patch("planner.api.send_approved", new_callable=AsyncMock, return_value="provider-001") as send:
            response = client.post("/v1/email-drafts", json={"to": ["ta@example.com"],
                                   "content": {"subject": "Office hours", "body": "Could we meet later?"}})
            self.assertEqual(response.status_code, 200, response.text)
            draft = EmailDraft.model_validate(response.json())
            digest = draft.approval_digest
            endpoint = f"/v1/email-drafts/{draft.id}/approve"
            self.assertEqual(client.post(endpoint, json={"approval_digest": "0" * 64}).status_code, 409)
            send.assert_not_awaited()
            approved = client.post(endpoint, json={"approval_digest": digest})
            self.assertEqual(approved.json()["status"], "sent")
            self.assertEqual(client.post(endpoint, json={"approval_digest": digest}).json()["status"], "sent")
            send.assert_awaited_once()
            self.assertEqual(send.await_args.args[-1].content, draft.content)
        api.state.store.close()
