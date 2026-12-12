import unittest
from datetime import timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

from planner.api import create_app, identity
from planner.chat import ChatRouter
from planner.fixture import demo_snapshot
from planner.major_registry import APPLIED_MATH_MS, mentioned_major, resolve_major
from planner.programs import applied_math_ms_rules
from planner.schema import Candidate, Citation, ProfileSettings, Requirement
from planner.workflow import PlanningWorkflow, eligible_sections


class GraduatePlanning(unittest.TestCase):
    def profile(self, **overrides):
        values = dict(school="SEAS", major="Math", degree_level="masters", year=1,
                      term="2027-spring", graduation_term="2028-spring", max_credits=21)
        return ProfileSettings(**{**values, **overrides})

    def offerings(self, fixture, courses):
        template = fixture.sections[0]
        meeting = template.meetings[0]
        return [template.model_copy(update={
            "id": code, "course_id": code, "title": title, "credits": credits,
            "status": "open", "prerequisites": [], "topics": [], "description": "",
            "meetings": [meeting.model_copy(update={
                "start": meeting.start + timedelta(days=index),
                "end": meeting.end + timedelta(days=index),
            })],
        }) for index, (code, title, credits) in enumerate(courses)]

    def test_degree_level_resolves_to_the_correct_program(self):
        self.assertEqual(resolve_major("SEAS", "Math"), "SEAS-APMA-BS")
        self.assertEqual(resolve_major("SEAS", "Math (M.S.)"), APPLIED_MATH_MS)
        self.assertEqual(mentioned_major("Plan my schedule for a master's in Applied Mathematics at SEAS"), APPLIED_MATH_MS)
        self.assertIsNone(resolve_major("CC", "Math", "masters"))
        self.assertIsNone(self.profile(major="Computer Science").to_plan_input())

    def test_graduate_plan_excludes_humanities_and_uses_the_published_credit_load(self):
        base = demo_snapshot()
        courses = self.offerings(base, [
            ("APMA E4008", "Advanced Linear Algebra", 3),
            ("APMA E4300", "Introduction to Numerical Methods", 3),
            ("APMA E4306", "Applied Stochastic Analysis", 3),
            ("APMA E6301", "Analytic Methods for PDEs", 3),
            ("COMS W4771", "Machine Learning", 3),
            ("IEOR E4004", "Optimization Models and Methods", 3),
            ("MATH UN1205", "Accelerated Multivariable Calculus", 4),
            ("AHIS UN2405", "Twentieth Century Art", 4),
            ("IEOR E4532", "Data Visualization", 1.5),
            ("APMA E6100", "Research Seminar", 0),
        ])
        snapshot = base.model_copy(update={"major": APPLIED_MATH_MS, "demo": False, "sections": courses,
                                          "requirements": applied_math_ms_rules(courses), "reviews": []})
        workflow = PlanningWorkflow()
        eligible_codes = {section.course_id for section in courses[:6]}
        for overrides, expected in (({}, 12), ({"preferred_workload": "challenging"}, 15),
                                    ({"year": 2}, 9), ({"graduate_credits_remaining": 6}, 6)):
            with self.subTest(overrides=overrides):
                inputs = self.profile(**overrides).to_plan_input()
                result = workflow.run(inputs, snapshot)
                self.assertEqual(result.type, "schedule_result", result)
                plan = result.recommended.candidate
                self.assertEqual(plan.credits, expected)
                self.assertTrue({s.course_id for s in plan.sections} <= eligible_codes)
                self.assertEqual(workflow.validator.errors(plan, inputs, snapshot), [])
        already_taken = ["COMS W4232", "COMS W4236", "COMS W4701", "IEOR E4106", "IEOR E4150"]
        inputs = self.profile(completed_course_codes=already_taken).to_plan_input()
        elective = Candidate(id="excess-elective", sections=[courses[4]], credits=3)
        self.assertIn("GRADUATE_REQUIREMENT_SLOTS_FILLED", workflow.validator.errors(elective, inputs, snapshot))
        humanities = Candidate(id="invalid", sections=[courses[7]], credits=courses[7].credits)
        self.assertIn("COURSE_OUTSIDE_PROGRAM", workflow.validator.errors(humanities, self.profile().to_plan_input(), snapshot))

    def test_undergraduate_applied_math_does_not_pad_a_plan_with_unrelated_classes(self):
        base = demo_snapshot()
        courses = self.offerings(base, [
            ("MATH UN1205", "Multivariable Calculus", 4),
            *[(f"AHIS UN{2200+i}", "Art History", 3) for i in range(6)],
        ])
        snapshot = base.model_copy(update={"major": "SEAS-APMA-BS", "demo": False, "sections": courses,
                                          "requirements": [], "reviews": []})
        inputs = self.profile(degree_level="undergraduate", preferred_workload="challenging").to_plan_input()
        result = PlanningWorkflow().run(inputs, snapshot)
        self.assertIn("MAJOR_FIT_UNAVAILABLE", result.codes)

    def test_minor_guides_free_electives_without_becoming_a_major(self):
        base = demo_snapshot()
        courses = self.offerings(base, [
            *[(f"COMS W{4100+i}", "Computer Science", 3) for i in range(4)],
            ("AHIS UN2405", "Twentieth Century Art", 3),
            ("PSYC UN2235", "Thinking and Decision Making", 3),
        ])
        snapshot = base.model_copy(update={"major": "SEAS-CS-BS", "demo": False, "sections": courses,
                                          "requirements": [], "reviews": []})
        inputs = self.profile(major="CS", degree_level="undergraduate", minor="Psychology", max_credits=15, year=3).to_plan_input()
        result = PlanningWorkflow().run(inputs, snapshot)
        self.assertEqual(result.type, "schedule_result", result)
        self.assertIn("PSYC UN2235", {s.course_id for s in result.recommended.candidate.sections})
        self.assertIn("Confirm minor credit", result.interest_fit_notes[0])

        sophomore = inputs.model_copy(update={"profile": inputs.profile.model_copy(update={"year": 2})})
        result = PlanningWorkflow().run(sophomore, snapshot)
        self.assertEqual(result.interest_fit_notes, [])

        requirement = Requirement(
            source=Citation(id="seas-core-arts", title="Required humanities", kind="requirement"),
            courses=["AHIS UN2405"], count=1,
        )
        result = PlanningWorkflow().run(inputs, snapshot.model_copy(update={"requirements": [requirement]}))
        codes = {s.course_id for s in result.recommended.candidate.sections}
        self.assertIn("AHIS UN2405", codes)
        self.assertNotIn("PSYC UN2235", codes)

    def test_saved_minor_and_interest_fill_available_slots_in_a_fresh_plan(self):
        base = demo_snapshot()
        required = ("COMS W3157", "CSEE W3827", "CSOR W4231")
        offerings = self.offerings(base, [
            (required[0], "Advanced Programming", 3),
            (required[1], "Fundamentals of Computer Systems", 3),
            (required[2], "Analysis of Algorithms", 3),
            ("IEOR E4511", "Industry Projects in Analytics and Operations Research", 3),
            ("IEOR E4998", "Technology Innovation and Entrepreneurship", 3),
            ("ASTR BC1754", "Stars, Galaxies, and Cosmology", 3),
            ("POLS GU4434", "Ethnic Politics across Post-Soviet Eurasia", 4),
            ("POLS UN2601", "International Politics", 4),
        ])
        requirements = [
            Requirement(source=Citation(id=f"seas-cs-core-{index}", kind="requirement", title=code),
                        courses=[code], count=1)
            for index, code in enumerate(required)
        ]
        requirements.append(Requirement(
            source=Citation(id="seas-cs-technical-electives", kind="requirement", title="General technical electives"),
            courses=["IEOR E4511", "IEOR E4998"], count=2,
        ))
        snapshot = base.model_copy(update={"demo": False, "sections": offerings,
                                          "requirements": requirements, "reviews": []})
        app = create_app(snapshot=snapshot, router=ChatRouter(model=""))
        self.addCleanup(app.state.store.close)
        owner = uuid4()
        app.dependency_overrides[identity] = lambda: owner
        profile = self.profile(major="CS", degree_level="undergraduate", year=4,
                               completed_course_codes=["COMS W3134", "POLS UN2601"])
        with TestClient(app) as client:
            saved = client.put("/v1/profile", json=profile.model_dump(mode="json"))
            self.assertEqual(saved.status_code, 200, saved.text)
            original = client.post("/v1/chat/messages", json={
                "message": "Plan my schedule", "client_message_id": str(uuid4()),
            }).json()
            first = {section["course_id"] for section in original["result"]["recommended"]["candidate"]["sections"]}
            self.assertEqual(first, {*required, "IEOR E4511", "IEOR E4998"})
            profile = profile.model_copy(update={"interests": ["astronomy"], "minor": "Political Science"})
            saved = client.put("/v1/profile", json=profile.model_dump(mode="json"))
            self.assertEqual(saved.status_code, 200, saved.text)
            revised = client.post("/v1/chat/messages", json={
                "message": "Plan my schedule", "client_message_id": str(uuid4()),
                "conversation_id": original["conversation_id"],
            }).json()["result"]
        self.assertEqual(revised["type"], "schedule_result", revised)
        self.assertEqual({section["course_id"] for section in revised["recommended"]["candidate"]["sections"]},
                         {*required, "ASTR BC1754", "POLS GU4434"})

        # Once all five slots advance required coursework, show the preference matches in alternatives.
        for code in ("IEOR E4511", "IEOR E4998"):
            requirements.insert(0, Requirement(
                source=Citation(id=f"seas-cs-required-{code}", kind="requirement", title=code), courses=[code], count=1,
            ))
        snapshot = snapshot.model_copy(update={"requirements": requirements})
        result = PlanningWorkflow().run(profile.to_plan_input(), snapshot)
        self.assertEqual({section.course_id for section in result.recommended.candidate.sections}, first)
        self.assertTrue(any("Other valid schedules include ASTR BC1754" in note for note in result.interest_fit_notes))
        self.assertTrue(any("Other valid schedules include POLS GU4434" in note for note in result.interest_fit_notes))

    def test_political_science_lecture_requires_a_verified_discussion(self):
        snapshot = demo_snapshot()
        lecture, discussion, standalone = self.offerings(snapshot, [
            ("POLS GU4134", "Modern Political Thought", 4),
            ("POLS GU4135", "Modern Political Thought Discussion", 0),
            ("POLS GU4434", "Ethnic Politics", 4),
        ])
        request = self.profile(major="CS", degree_level="undergraduate", year=4).to_plan_input()
        validator = PlanningWorkflow().validator
        eligible = eligible_sections([lecture, standalone], request)
        self.assertEqual(eligible, [standalone])
        single = Candidate(id="lecture-only", sections=[lecture], credits=lecture.credits)
        self.assertIn("LINKED_SECTION_MISSING", validator.errors(single, request, snapshot.model_copy(update={"sections": [lecture]})))

        linked = lecture.model_copy(update={"linked_section_ids": [discussion.id]})
        discussion = discussion.model_copy(update={"course_id": lecture.course_id})
        bundle = Candidate(id="with-discussion", sections=[linked, discussion], credits=linked.credits)
        self.assertEqual(eligible_sections([linked, discussion], request), [linked, discussion])
        linked_snapshot = snapshot.model_copy(update={"sections": [linked, discussion]})
        self.assertNotIn("LINKED_SECTION_MISSING", validator.errors(bundle, request, linked_snapshot))

    def test_applied_math_uses_technical_options_when_few_direct_courses_fit(self):
        base = demo_snapshot()
        offerings = self.offerings(base, [
            ("MATH GU4155", "Probability Theory", 3), ("COMS W4771", "Machine Learning", 3),
            ("IEOR E4106", "Stochastic Models", 3), ("STAT GU4204", "Statistical Inference", 3),
            ("CIEN E4135", "Engineering Mechanics", 3), ("AHIS UN2405", "Twentieth Century Art", 3),
            ("COMS W4460", "Technology Entrepreneurship", 3),
        ])
        snapshot = base.model_copy(update={"major": "SEAS-APMA-BS", "demo": False, "sections": offerings,
                                          "requirements": [], "reviews": []})
        profile = self.profile(degree_level="undergraduate", year=3, minor="Math",
                               interests=["machine learning"], preferred_workload="challenging")
        result = PlanningWorkflow().run(profile.to_plan_input(), snapshot)
        self.assertEqual(result.type, "schedule_result", result)
        codes = {s.course_id for s in result.recommended.candidate.sections}
        self.assertEqual(len(codes), 6)
        self.assertIn("MATH GU4155", codes)
        self.assertIn("COMS W4771", codes)
        self.assertTrue(any("technical elective options" in note for note in result.interest_fit_notes))
        self.assertFalse(any("your Math minor" in note for note in result.interest_fit_notes))


class ChatHistory(unittest.TestCase):
    def test_recent_chats_can_resume_and_are_private(self):
        app = create_app(snapshot=demo_snapshot(), router=ChatRouter(model=""))
        owner = [uuid4()]
        app.dependency_overrides[identity] = lambda: owner[0]
        with TestClient(app) as client:
            def send(text, chat=None):
                response = client.post("/v1/chat/messages", json={
                    "message": text, "client_message_id": str(uuid4()), "conversation_id": chat,
                })
                self.assertEqual(response.status_code, 200, response.text)
                return response.json()["conversation_id"]

            chats = [send(f"Hello, thread {index}") for index in range(4)]
            send("This is a follow-up", chats[1])
            history = client.get("/v1/chat/history")
            self.assertEqual(history.headers["Cache-Control"], "private, no-store")
            self.assertEqual([chat["conversation_id"] for chat in history.json()], [chats[1], chats[3], chats[2]])
            url = f"/v1/chat/notebook?conversation_id={chats[1]}"
            history = client.get(url).json()
            self.assertEqual([item["message"] for item in history["turns"]], ["Hello, thread 1", "This is a follow-up"])
            self.assertEqual(send("Resume this chat", history["conversation_id"]), chats[1])
            self.assertEqual(client.get("/v1/chat/notebook").json()["conversation_id"], chats[1])

            owner[0] = uuid4()
            self.assertEqual(client.get("/v1/chat/history").json(), [])
            self.assertEqual(client.get(url).status_code, 404)

    def test_minor_and_graduate_settings_are_saved(self):
        app = create_app(snapshot=demo_snapshot(), router=ChatRouter(model=""))
        student = uuid4()
        app.dependency_overrides[identity] = lambda: student
        with TestClient(app) as client:
            payload = dict(school="SEAS", major="Math", minor="Statistics", degree_level="masters", year=1,
                           term="2027-spring", graduation_term="2028-spring", max_credits=18,
                           graduate_credits_remaining=9)
            self.assertEqual(client.put("/v1/profile", json=payload).status_code, 200)
            profile = ProfileSettings.model_validate(client.get("/v1/profile").json())
            inputs = profile.to_plan_input()
            self.assertEqual(inputs.profile.minor, "Statistics")
            self.assertEqual(inputs.profile.major, APPLIED_MATH_MS)
            self.assertEqual(inputs.profile.max_credits, 9)
