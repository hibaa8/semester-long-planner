import asyncio
from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
from agents.usage import Usage

from planner.api import create_app, identity
from planner.calendar import CalendarUnavailable
from planner.chat import ChatRouter
from planner.comparison import BlindJudgment, OneShotChoice, OneShotResult, generate_one_shot, judge_schedules
from planner.fixture import demo_snapshot
from planner.workflow import PlanningWorkflow
from test_planner import request


class ComparisonTests(TestCase):
    def setUp(self):
        self.app = create_app(router=ChatRouter(model="test-model"))
        self.owner = uuid4()
        self.app.dependency_overrides[identity] = lambda: self.owner
        self.client = TestClient(self.app)

    def test_agents_usage_starts_with_compatible_openai_token_details(self):
        self.assertEqual(Usage().input_tokens_details.cached_tokens, 0)

    def test_one_shot_retries_a_transient_model_timeout(self):
        snapshot = demo_snapshot()
        inputs = request()
        inputs.profile.completed_courses = ["DEMO-CS3"]
        choice = OneShotChoice(course_codes=["DEMO-CS1"], rationale="A single proposal")
        with (patch("planner.comparison._run", new_callable=AsyncMock,
                    side_effect=[TimeoutError(), choice]) as run,
              patch("planner.comparison.asyncio.sleep", new_callable=AsyncMock) as sleep):
            result = asyncio.run(generate_one_shot("test-model", inputs, snapshot, PlanningWorkflow()))
        self.assertEqual(run.await_count, 2)
        sleep.assert_awaited_once_with(1)
        self.assertEqual(result.candidate.sections[0].id, "DEMO-CS1-A")
        payload = run.await_args.args[-1]
        self.assertEqual(set(payload), {"target_term", "profile", "available_courses", "planning_context", "sources"})
        self.assertEqual(payload["profile"]["completed_courses"], ["DEMO-CS3"])
        self.assertEqual(payload["profile"]["school"], "Columbia Engineering")
        self.assertEqual(payload["profile"]["major"], "SEAS-CS-BS")
        self.assertEqual(payload["profile"]["major_name"], "Computer Science")
        self.assertEqual(payload["profile"]["year"], 3)
        self.assertNotIn("google_calendar_ids", str(payload))
        self.assertIn("computer-science-bs", payload["sources"]["program_bulletin"])
        self.assertIn("requirements", payload["planning_context"])
        self.assertIn("DEMO-CS1", {course["code"] for course in payload["available_courses"]})

    def test_one_shot_timeout_returns_a_useful_error(self):
        plan = self.client.post("/v1/plans", json=request().model_dump(mode="json")).json()
        route = f"/v1/plans/{plan['plan_id']}/one-shot"
        with (patch("planner.comparison._run", new_callable=AsyncMock,
                    side_effect=TimeoutError()) as run,
              patch("planner.comparison.asyncio.sleep", new_callable=AsyncMock)):
            response = self.client.post(route)
        self.assertEqual(response.status_code, 503)
        self.assertIn("timed out after a retry", response.json()["detail"])
        self.assertEqual(run.await_count, 2)

    def test_one_shot_matches_courses_to_nonoverlapping_sections(self):
        choice = OneShotChoice(course_codes=["DEMO-CS1", "DEMO-CS3", "DEMO-CS4", "DEMO-MATH"],
                               rationale="Synthetic course choice")
        with patch("planner.comparison._run", new_callable=AsyncMock, return_value=choice):
            result = asyncio.run(generate_one_shot("test-model", request(), demo_snapshot(), PlanningWorkflow()))
        self.assertEqual(result.validation_errors, [])
        self.assertIn("DEMO-CS1-B", {section.id for section in result.candidate.sections})

    def test_one_shot_uses_prior_courses_as_prerequisites_and_excludes_repeats(self):
        inputs = request()
        inputs.profile.completed_courses = ["DEMO-CS3"]
        snapshot = demo_snapshot()
        next(section for section in snapshot.sections if section.course_id == "DEMO-CS5").prerequisites = [["DEMO-CS3"]]
        next(section for section in snapshot.sections if section.course_id == "DEMO-MATH").prerequisites = None
        desired = ["DEMO-CS1", "DEMO-CS2", "DEMO-CS4", "DEMO-CS5"]
        proposals = [OneShotChoice(course_codes=codes, rationale="Synthetic course sequence")
                     for codes in (desired, [*desired, "DEMO-CS3"])]
        with patch("planner.comparison._run", new_callable=AsyncMock, side_effect=proposals) as run:
            result = asyncio.run(generate_one_shot("test-model", inputs, snapshot, PlanningWorkflow()))
            repeat = asyncio.run(generate_one_shot("test-model", inputs, snapshot, PlanningWorkflow()))
        payload = run.await_args.args[-1]
        self.assertEqual(payload["profile"]["completed_courses"], ["DEMO-CS3"])
        self.assertEqual({course["code"] for course in payload["available_courses"]}, set(desired))
        self.assertEqual(result.validation_errors, [])
        self.assertEqual(repeat.validation_errors, ["ALREADY_COMPLETED"])

    def test_one_shot_picks_the_section_that_meets_the_credit_range(self):
        inputs = request()
        inputs.profile.max_credits = 13
        inputs.profile.min_credits = 13
        snapshot = demo_snapshot()
        next(section for section in snapshot.sections if section.id == "DEMO-CS1-B").credits = 4
        choice = OneShotChoice(course_codes=["DEMO-CS1", "DEMO-CS2", "DEMO-CS4", "DEMO-MATH"],
                               rationale="Synthetic mixed-credit sections")
        with patch("planner.comparison._run", new_callable=AsyncMock, return_value=choice):
            result = asyncio.run(generate_one_shot("test-model", inputs, snapshot, PlanningWorkflow()))
        self.assertEqual(result.validation_errors, [])
        self.assertEqual(result.candidate.credits, 13)
        self.assertIn("DEMO-CS1-B", {section.id for section in result.candidate.sections})

    def test_one_shot_offers_verified_courses_and_keeps_required_linked_sections(self):
        snapshot = demo_snapshot().model_copy(update={"demo": False})
        lecture = snapshot.sections[0]
        lab = snapshot.sections[6].model_copy(update={
            "id": "DEMO-CS1-LAB", "course_id": lecture.course_id, "credits": 0,
            "meetings": [meeting.model_copy(update={
                "start": meeting.start - timedelta(hours=1), "end": meeting.end - timedelta(hours=1),
            }) for meeting in lecture.meetings],
        })
        lecture.linked_section_ids = [lab.id]
        snapshot.sections = [section for section in snapshot.sections if section.id != "DEMO-CS1-B"] + [lab]
        snapshot.sections[-2].status = "closed"
        expected = {lecture.course_id, "DEMO-CS2", "DEMO-CS4", "DEMO-CS5"}
        choice = OneShotChoice(course_codes=sorted(expected), rationale="Choose from term offerings.")
        with patch("planner.comparison._run", new_callable=AsyncMock, return_value=choice) as run:
            result = asyncio.run(generate_one_shot("test-model", request(), snapshot, PlanningWorkflow()))
        run.assert_awaited_once()
        payload = run.await_args.args[-1]
        available = {row["code"]: row for row in payload["available_courses"]}
        self.assertTrue(expected <= available.keys())
        self.assertNotIn("DEMO-MATH", available)
        self.assertEqual(available[lecture.course_id]["credits"], lecture.credits)
        self.assertIn(lab.id, {section.id for section in result.candidate.sections})
        self.assertEqual(result.validation_errors, [])

    def test_one_shot_leaves_unmatched_courses_invalid_instead_of_filling_them_in(self):
        choice = OneShotChoice(course_codes=["COMS W9999"], rationale="Synthetic unoffered course")
        with patch("planner.comparison._run", new_callable=AsyncMock, return_value=choice) as run:
            result = asyncio.run(generate_one_shot("test-model", request(), demo_snapshot(), PlanningWorkflow()))
        run.assert_awaited_once()
        self.assertEqual(result.candidate.sections, [])
        self.assertEqual(result.validation_errors, ["COURSE_NOT_OFFERED", "NO_SECTIONS_PROPOSED"])

    def test_invalid_one_shot_can_be_regenerated_and_valid_result_is_cached(self):
        plan = self.client.post("/v1/plans", json=request().model_dump(mode="json")).json()
        route = f"/v1/plans/{plan['plan_id']}/one-shot"
        choices = [
            OneShotChoice(course_codes=["DEMO-CS1", "DEMO-CS2"], rationale="Too few credits"),
            OneShotChoice(course_codes=["DEMO-CS1", "DEMO-CS2", "DEMO-CS4", "DEMO-MATH"],
                          rationale="Within the credit range"),
        ]
        with patch("planner.comparison._run", new_callable=AsyncMock, side_effect=choices) as run:
            first = self.client.post(route)
            second = self.client.post(route)
            third = self.client.post(route)
        self.assertEqual(first.status_code, 200)
        self.assertIn("CREDITS_OUT_OF_RANGE", first.json()["validation_errors"])
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["validation_errors"], [])
        self.assertEqual(third.json(), second.json())
        self.assertEqual(run.await_count, 2)
        self.assertEqual(run.await_args.args[1], "gpt-6-sol")
        self.assertEqual(set(run.await_args_list[0].args[-1]),
                         {"target_term", "profile", "available_courses", "planning_context", "sources"})

    def test_one_shot_and_evaluation_do_not_query_connected_calendar(self):
        plan = self.client.post("/v1/plans", json=request().model_dump(mode="json")).json()
        route = f"/v1/plans/{plan['plan_id']}"
        self.app.state.store.put("calendar_connections", self.owner, "calendar",
                                 {"refresh_token": "expired"})
        choice = OneShotChoice(
            course_codes=["DEMO-CS1", "DEMO-CS2", "DEMO-CS4", "DEMO-MATH"],
            rationale="Synthetic schedule",
        )
        marks = {criterion: {"score": 7, "reason": "Synthetic comparison"}
                 for criterion in ("calendar", "workload", "degree_fit", "preferences")}
        judgment = BlindJudgment.model_validate({"a": marks, "b": marks})
        with (patch("planner.api.GoogleCalendar.busy", new_callable=AsyncMock,
                    side_effect=CalendarUnavailable("Calendar is disconnected")) as busy,
              patch("planner.comparison._run", new_callable=AsyncMock,
                    side_effect=[choice, judgment])):
            proposal = self.client.post(route + "/one-shot")
            evaluation = self.client.post(route + "/evaluate")
        self.assertEqual(proposal.status_code, 200)
        self.assertEqual(proposal.json()["validation_errors"], [])
        self.assertEqual(evaluation.status_code, 200)
        self.assertEqual("no saved planner availability blocks", evaluation.json()["evidence"]["calendar_coverage"])
        busy.assert_not_awaited()

    def test_reversing_the_labels_exposes_positional_judge_bias(self):
        snapshot = demo_snapshot()
        workflow = PlanningWorkflow()
        inputs = request()
        inputs.profile.preferred_workload = "light"
        result = workflow.run(inputs, snapshot)
        primary = result.recommended.candidate
        baseline = OneShotResult(candidate=result.alternatives[0].candidate, rationale="Hidden generator rationale",
                                 validation_errors=[])
        marks = lambda score: {criterion: {"score": score, "reason": "Example judge evidence"}
                               for criterion in ("calendar", "workload", "degree_fit", "preferences")}
        response = BlindJudgment.model_validate({"a": marks(9), "b": marks(7)})
        with patch("planner.comparison._run", new_callable=AsyncMock, return_value=response) as run:
            first, second = [asyncio.run(judge_schedules("test-model", primary, baseline, inputs, snapshot,
                                                         workflow, [], primary_first=position))
                             for position in (True, False)]
        self.assertEqual((first.winner, second.winner), ("primary", "one_shot"))
        self.assertEqual(first.primary.score + second.primary.score,
                         first.one_shot.score + second.one_shot.score)
        payload_a, payload_b = [call.args[-1] for call in run.await_args_list]
        self.assertEqual(payload_a["schedules"]["A"], payload_b["schedules"]["B"])
        self.assertEqual(payload_a["schedules"]["B"], payload_b["schedules"]["A"])
        self.assertEqual(payload_a["profile"]["preferred_workload"], "light")
        self.assertIsNone(payload_a["schedules"]["A"]["workload_fit"]["score"])
        self.assertNotIn(baseline.rationale, str(payload_a))

    def test_reuses_an_alternative_for_a_new_professor_and_regenerates_for_an_unmatched_subject(self):
        snapshot = demo_snapshot()
        snapshot.sections = [
            section.model_copy(update={"instructor": "EXAMPLE, JESSIE A"})
            if section.id == "DEMO-CS1-B" else section for section in snapshot.sections
        ]
        app = create_app(snapshot=snapshot, router=ChatRouter(model=""))
        app.dependency_overrides[identity] = lambda: self.owner
        client = TestClient(app)

        def chat(text, **context):
            response = client.post("/v1/chat/messages", json={
                "message": text, "client_message_id": str(uuid4()), **context,
            })
            self.assertEqual(response.status_code, 200)
            report = client.get("/v1/traces/" + response.headers["X-Planner-Run-ID"]).json()
            return response.json(), {step["name"] for step in report["steps"]}

        inputs = request().model_dump(mode="json")
        inputs["profile"]["max_credits"] = 18
        initial, _ = chat("Plan my schedule", plan_input=inputs)
        context = {"conversation_id": initial["conversation_id"]}
        initial_ids = {item["candidate"]["id"] for item in initial["result"]["alternatives"]}
        result, steps = chat("I prefer Professor Jessie Example.", **context)
        self.assertIn("Revalidated existing alternatives", result["result"]["revision_note"])
        self.assertIn(result["result"]["recommended"]["candidate"]["id"], initial_ids)
        self.assertIn("DEMO-CS1-B", [s["id"] for s in result["result"]["recommended"]["candidate"]["sections"]])
        self.assertNotIn("Scheduling Agent", steps)

        result, steps = chat("I want to focus on marine biology.", **context)
        self.assertIn("Scheduling Agent", steps)
        self.assertIn("could not verify subject marine biology", result["result"]["revision_note"])
        record = app.state.store.get("plans", self.owner, result["result"]["plan_id"])
        self.assertEqual(record.inputs.profile.preferred_instructors, ["Jessie Example"])
        self.assertCountEqual(record.inputs.profile.interests, ["systems", "marine biology"])
        result, steps = chat("Avoid Professor Jessie Example.", **context)
        self.assertIn("Revalidated existing alternatives", result["result"]["revision_note"])
        self.assertNotIn("DEMO-CS1-B", [s["id"] for s in result["result"]["recommended"]["candidate"]["sections"]])
        self.assertNotIn("Scheduling Agent", steps)
        record = app.state.store.get("plans", self.owner, result["result"]["plan_id"])
        self.assertEqual(record.inputs.profile.preferred_instructors, [])
        self.assertEqual(record.inputs.profile.excluded_instructors, ["Jessie Example"])
        result, _ = chat("I prefer Professor Jessie Example.", **context)
        record = app.state.store.get("plans", self.owner, result["result"]["plan_id"])
        self.assertEqual(record.inputs.profile.preferred_instructors, ["Jessie Example"])
        self.assertEqual(record.inputs.profile.excluded_instructors, [])

    def test_baseline_is_opt_in_and_judge_receives_blind_schedules(self):
        body = request().model_dump(mode="json")
        body["profile"]["goals"] = ["Software systems"]
        marks = {item: {"score": 9, "reason": "Test evidence"}
                 for item in ("calendar", "workload", "degree_fit", "preferences")}
        result = BlindJudgment.model_validate({"a": marks, "b": marks})
        proposal = OneShotChoice(course_codes=["unknown-course"], rationale="Private baseline reasoning")
        with patch("planner.comparison._run", new_callable=AsyncMock, side_effect=[proposal, result]) as run:
            primary = self.client.post("/v1/plans", json=body).json()
            route = f"/v1/plans/{primary['plan_id']}"
            reference = self.client.get("/v1/comparison/reference").json()
            self.assertNotIn("release", reference)
            self.assertIn("| Case | Program |", reference["benchmark"])
            self.assertEqual(len(reference["cases"]), 20)
            first = reference["cases"][0]
            self.assertEqual((first["year"], first["major"], first["school"]),
                             (1, "Computer Science", "Columbia Engineering (SEAS)"))
            self.assertIn("Interests: discrete mathematics", first["preferences"])
            self.assertIn("12–16 credits", first["preferences"])
            self.assertNotIn("original", first)
            self.assertIn("No classes before 9:00 AM", reference["cases"][3]["preferences"])
            self.assertTrue(reference["cases"][0]["planner"][0]["title"])
            self.assertTrue(reference["cases"][0]["judgment"]["primary"]["marks"]["calendar"]["reason"])
            self.assertEqual(self.client.post(route + "/evaluate").status_code, 409)
            run.assert_not_awaited()
            response = self.client.post(route + "/one-shot")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(run.await_args.args[2], reference["prompt"])
            self.assertIn("COURSE_NOT_OFFERED", response.json()["validation_errors"])
            with patch("planner.comparison.randbelow", return_value=1):
                evaluation = self.client.post(route + "/evaluate")
            self.assertEqual(evaluation.status_code, 200)
            data = evaluation.json()
            self.assertEqual(data["winner"], "primary")
            self.assertEqual(data["primary"]["label"], "B")
            self.assertLessEqual(data["one_shot"]["score"], 4)
            self.assertEqual(run.await_count, 2)
            judge = run.await_args.args[-1]
            self.assertEqual(set(judge["schedules"]), {"A", "B"})
            self.assertEqual(judge["profile"]["goals"], ["Software systems"])
            for schedule in judge["schedules"].values():
                self.assertEqual(set(schedule), {"sections", "credits", "validation_errors", "instructor_evidence",
                                                 "verified_requirement_matches"})
            history = self.client.get("/v1/comparison/history")
            self.assertEqual(history.headers["cache-control"], "private, no-store")
            self.assertEqual(history.json()[0]["judgment"], data)
            self.assertTrue(history.json()[0]["planner"][0]["title"])
        self.owner = uuid4()
        self.assertEqual(self.client.post(route + "/evaluate").status_code, 404)
        self.assertEqual(self.client.get("/v1/comparison/history").json(), [])

    def test_one_shot_uses_profile_without_calendar_and_saved_searches_are_private(self):
        created = self.client.post("/v1/chat/messages", json={"message": "Plan my schedule",
                                   "client_message_id": str(uuid4()), "plan_input": request().model_dump(mode="json")})
        plan_id = created.json()["result"]["plan_id"]
        route = f"/v1/plans/{plan_id}"
        choice = OneShotChoice(course_codes=[], rationale="Fixture proposal")
        with patch("planner.comparison._run", new_callable=AsyncMock, return_value=choice) as run:
            self.assertEqual(self.client.post(route + "/one-shot").status_code, 200)
            payload = run.await_args.args[-1]
            self.assertEqual(payload["profile"]["school"], "Columbia Engineering")
            self.assertEqual(payload["profile"]["major"], "SEAS-CS-BS")
            self.assertEqual(payload["profile"]["major_name"], "Computer Science")
            self.assertEqual(payload["profile"]["year"], 3)
            self.assertEqual(payload["profile"]["completed_courses"], [])
            self.assertEqual(payload["target_term"], "2027-spring")
            self.assertNotIn("google_calendar_ids", str(payload))
            self.assertTrue(payload["available_courses"])
            run.assert_awaited_once()
        self.assertEqual(self.client.get("/v1/chat/searches").json()[0]["query"], "Plan my schedule")
        self.owner = uuid4()
        self.assertEqual(self.client.get("/v1/chat/searches").json(), [])

    def test_followups_use_conversation_schedule_and_explicit_term(self):
        app = create_app(router=ChatRouter(model=""))
        app.dependency_overrides[identity] = lambda: self.owner
        client = TestClient(app)

        def chat(message, **fields):
            return client.post("/v1/chat/messages", json={
                "message": message, "client_message_id": str(uuid4()), **fields,
            }).json()

        plan = chat("Plan my schedule", plan_input=request().model_dump(mode="json"))
        self.assertEqual(plan["result"]["type"], "schedule_result")
        conversation = {"conversation_id": plan["conversation_id"]}
        self.assertIn("Tuesday", chat("What classes do I have on Tuesday?", **conversation)["result"]["message"])
        email = chat("Write an email to my professor about office hours.", **conversation)["result"]
        self.assertEqual(email["message"], "")
        self.assertTrue(email["show_email_composer"])
        self.assertIn("office hours", email["email_purpose"])
        self.assertEqual(client.put("/v1/profile", json={
            "major": "CS", "school": "SEAS", "term": "2027-spring",
            "graduation_term": "2028-spring", "year": 3, "max_credits": 12,
        }).status_code, 200)
        different = chat("Plan my schedule for fall 2027.", **conversation)
        self.assertEqual(different["result"]["type"], "blocked")
        self.assertIn("SNAPSHOT_UNAVAILABLE", different["result"]["codes"])

    def test_notebook_restores_only_the_signed_in_students_latest_chat(self):
        fragment = "What’s my current schedule?"
        first = self.client.post("/v1/chat/messages", json={
            "message": fragment, "client_message_id": str(uuid4()),
        }).json()
        saved = self.client.get("/v1/chat/notebook")
        self.assertEqual(saved.json()["conversation_id"], first["conversation_id"])
        self.assertEqual(saved.json()["turns"][0]["message"], fragment)
        self.assertEqual(saved.headers["Cache-Control"], "private, no-store")
        self.owner = uuid4()
        self.assertEqual(self.client.get("/v1/chat/notebook").json()["turns"], [])
        response = self.client.post("/v1/chat/messages", json={
            "message": "What about that one?", "conversation_id": first["conversation_id"],
            "client_message_id": str(uuid4()),
        })
        self.assertEqual(response.status_code, 404)

    def test_upcoming_deadlines_exclude_past_semester_items(self):
        app = create_app(router=ChatRouter(model=""))
        app.dependency_overrides[identity] = lambda: self.owner
        client = TestClient(app)
        now = datetime.now(timezone.utc)
        for title, offset in (("Past deadline", -3), ("Future deadline", 3)):
            start = now + timedelta(days=offset)
            response = client.post("/v1/semester/events", json={
                "idempotency_key": str(uuid4()), "kind": "deadline", "title": title, "details": "",
                "when": {"start": start.isoformat(), "end": (start + timedelta(minutes=10)).isoformat()},
            })
            self.assertEqual(response.status_code, 200)
        response = client.post("/v1/chat/messages", json={
            "message": "What are my upcoming deadlines?", "client_message_id": str(uuid4()),
        })
        self.assertIn("Future deadline", response.json()["result"]["message"])
        self.assertNotIn("Past deadline", response.json()["result"]["message"])


    def test_revision_revalidates_alternatives_without_a_new_search(self):
        with patch.dict("os.environ", {"OPENAI_API_KEY": ""}):
            app = create_app(router=ChatRouter(model=""))
        app.dependency_overrides[identity] = lambda: self.owner
        client = TestClient(app)
        body = request().model_dump(mode="json")
        body["profile"]["max_credits"] = 18
        initial = client.post("/v1/chat/messages", json={
            "message": "Plan my schedule", "plan_input": body, "client_message_id": str(uuid4()),
        }).json()
        self.assertEqual(len(initial["result"]["recommended"]["candidate"]["sections"]), 5)
        self.assertTrue(initial["result"]["alternatives"][0]["ranking_reason"])
        self.assertEqual(len(initial["result"]["alternatives"]) + len(initial["result"]["rejected"]) + 1,
                         initial["result"]["generated_count"])
        for prompt, count in (("I want 4 classes", 4), ("I was doing 4 classes but I want 5 classes", 5)):
            response = client.post("/v1/chat/messages", json={
                "message": prompt, "client_message_id": str(uuid4()), "conversation_id": initial["conversation_id"],
            })
            result = response.json()["result"]
            self.assertIn("Revalidated existing alternatives", result["revision_note"])
            self.assertEqual(len(result["recommended"]["candidate"]["sections"]), count)
            trace = client.get("/v1/traces/" + response.headers["X-Planner-Run-ID"]).json()
            names = [item["name"] for item in trace["agent_summaries"]]
            self.assertIn("Validator · review existing candidates", names)
            self.assertIn("Evaluation Agent", names)
            self.assertNotIn("Scheduling Agent", names)

    def test_revision_regenerates_if_no_stored_candidate_matches(self):
        app = create_app(router=ChatRouter(model=""))
        app.dependency_overrides[identity] = lambda: self.owner
        client = TestClient(app)
        body = request().model_dump(mode="json")
        body["profile"].update(max_credits=18, course_count=4)
        initial = client.post("/v1/chat/messages", json={
            "message": "Plan my schedule", "plan_input": body, "client_message_id": str(uuid4()),
        }).json()
        response = client.post("/v1/chat/messages", json={
            "message": "I want more classes", "client_message_id": str(uuid4()),
            "conversation_id": initial["conversation_id"],
        })
        proposal = response.json()["result"]
        self.assertIn("built and verified new schedules", proposal["revision_note"])
        self.assertEqual(len(proposal["recommended"]["candidate"]["sections"]), 5)
