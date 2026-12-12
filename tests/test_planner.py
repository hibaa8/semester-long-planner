import asyncio
from datetime import timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from planner.api import create_app, identity
from planner.chat import ChatIntent, ChatRouter
from planner.fixture import demo_snapshot
from planner.schema import Candidate, Citation, EmailContent, EmailContext, EmailRequest, PlanInput, Requirement, Review, ScheduleResult
from planner.mail import draft_email
from planner.preference_evidence import interest_evidence
from planner.programs import expand_college_science
from planner.workflow import EvaluationAgent, PlanningWorkflow, TeacherAgent, requirement_assignment
from planner.review_summary import summarize_reviews


class ScheduleRanking(unittest.TestCase):
    def test_review_synopsis_summarizes_mixed_feedback_without_reprinting_reviews(self):
        source = Citation(id="review", kind="review", title="Matched review")
        reviews = [
            Review(source=source, section_id="class", fit=1, heavy=False,
                   summary="CANNOT RECOMMEND ENOUGH. Kind and approachable.", workload="Super manageable."),
            Review(source=source, section_id="class", fit=.4,
                   summary="The lectures felt dry. Programming assignments and three exams."),
            Review(source=source, section_id="class", fit=.2,
                   summary="Worst thing ever. Programming assignments are hard."),
        ]
        summary = summarize_reviews(reviews)
        self.assertIn("mixed, leaning negative", summary)
        self.assertIn("approachable", summary)
        self.assertIn("dry classes", summary)
        self.assertIn("manageable", summary)
        self.assertIn("assignments and exams", summary)
        self.assertNotIn("CANNOT RECOMMEND ENOUGH", summary)

    def test_reassigns_overlapping_requirements_and_keeps_statistics_alternatives_exclusive(self):
        def rule(id_, courses):
            return Requirement(source=Citation(id=id_, kind="requirement", title=id_), courses=courses, count=1)

        rules = [rule("distribution", ["PSYC UN2235", "PSYC UN3220"]), rule("seminar", ["PSYC UN3220"]),
                 rule("statistics", ["STAT UN1101", "STAT UN1201"])]
        result = requirement_assignment(rules, {"PSYC UN3220"}, ["PSYC UN2235", "STAT UN1101", "STAT UN1201"])
        self.assertEqual(result, {(0, 0): "PSYC UN2235", (1, 0): "PSYC UN3220", (2, 0): "STAT UN1101"})

    def test_columbia_science_counts_toward_major_and_uses_distinct_science_courses(self):
        def rule(id_, courses):
            return Requirement(source=Citation(id=id_, kind="requirement", title=id_), courses=courses, count=1)

        requirements = [rule("cc-psyc-ba-group1", ["PSYC UN2235"]), rule("cc-psyc-ba-group2", ["PSYC UN2450"]),
                        rule("cc-core-science-b", ["PSYC UN1001"]), rule("cc-core-science-c", ["PSYC UN1001"])]
        rules = expand_college_science(requirements, [])
        once = requirement_assignment(rules, {"PSYC UN2235", "PSYC BC2129"}, ["PSYC UN2235"])
        self.assertEqual(once, {(0, 0): "PSYC UN2235", (2, 0): "PSYC UN2235"})
        twice = requirement_assignment(rules, {"PSYC UN2235", "PSYC UN2450"})
        self.assertEqual(twice, {(0, 0): "PSYC UN2235", (1, 0): "PSYC UN2450",
                                 (2, 0): "PSYC UN2235", (3, 0): "PSYC UN2450"})

    def test_subject_breadth_preserves_evidence_for_narrower_interests(self):
        section = demo_snapshot().sections[0].model_copy(update={
            "course_id": "LING GU4022", "title": "Word and Grammar", "description": "", "topics": [],
        })
        self.assertEqual(interest_evidence(section, "linguistics"), "subject area")
        self.assertIsNone(interest_evidence(section, "natural language processing"))
        exact = section.model_copy(update={"title": "Computational Linguistics"})
        self.assertEqual(interest_evidence(exact, "NLP"), "course title")

    def test_catalog_description_and_verified_professor_preferences_affect_ranking(self):
        source = demo_snapshot().sections[0]
        john = source.model_copy(update={"id": "one", "title": "Special topics", "topics": [],
                                         "description": "Applications of artificial intelligence.",
                                         "instructor": "PARK, JOHN M"})
        jane = john.model_copy(update={"id": "two", "instructor": "Jane Park"})
        offered = [Candidate(id=s.id, sections=[s], credits=s.credits) for s in (john, jane)]
        review_source = Citation(id="review", kind="review", title="Review")
        snapshot = demo_snapshot().model_copy(update={"sections": [john, jane], "requirements": [], "reviews": [
            Review(source=review_source, section_id="one", summary="The class was discussion-based."),
            Review(source=review_source, section_id="two", summary="It was not discussion-based.", fit=1),
        ]})
        inputs = request()
        inputs.profile.interests = ["AI"]
        inputs.profile.preferred_instructors = ["John Park"]
        inputs.profile.preferred_teaching_styles = ["discussion-based"]
        evidence = TeacherAgent().enrich(offered, snapshot)
        winner, alternatives = EvaluationAgent().choose(offered, evidence, inputs, snapshot)
        self.assertEqual(winner.candidate.id, "one")
        self.assertEqual(winner.components["preference_match"], .5)
        self.assertEqual(winner.components["instructor_fit"], 1)
        self.assertEqual(alternatives[0].components["instructor_fit"], 0)


def request():
    return PlanInput.model_validate({
        "term": "2027-spring",
        "profile": {
            "major": "SEAS-CS-BS", "year": 3, "completed_courses": [],
            "graduation_term": "2028-spring", "min_credits": 12, "max_credits": 12,
            "interests": ["systems"],
        },
    })


class Workflows(unittest.TestCase):
    def test_exact_course_count_search_can_use_a_low_credit_course(self):
        snapshot, inputs = demo_snapshot(), request()
        inputs.profile.course_count = 5
        inputs.profile.max_credits = 16
        base = snapshot.sections[0]
        # The first 24 groups all carry four credits. Five courses fit only
        # when the search reaches both lower-credit groups at the end.
        sections = [
            base.model_copy(update={"id": f"course-{i}", "course_id": f"DEMO-C{i:02}",
                                    "credits": credits, "meetings": []})
            for i, credits in enumerate([4] * 24 + [3, 1])
        ]
        candidates, _ = PlanningWorkflow().scheduling.generate(
            [[section] for section in sections], inputs, use_load_target=True,
        )
        self.assertTrue(candidates)
        for candidate in candidates:
            self.assertEqual(candidate.credits, 16)
            self.assertEqual(len(candidate.sections), 5)
            self.assertIn(sections[-1].id, {section.id for section in candidate.sections})

    def test_live_recommendations_respect_school_and_workload_course_counts(self):
        from planner.course_load import count_courses
        from planner.chat import local_schedule_changes

        fixture = demo_snapshot()
        base = fixture.sections[0]
        meeting = base.meetings[0]
        sections = [
            base.model_copy(update={
                "id": f"load-{i}", "course_id": f"COMS W49{i:02}", "credits": 3,
                "meetings": [meeting.model_copy(update={
                    "start": meeting.start + timedelta(days=i), "end": meeting.end + timedelta(days=i),
                })],
            }) for i in range(6)
        ]
        for major, phrase, ceiling, count in (
            ("SEAS-CS-BS", "", 18, 5),
            ("SEAS-CS-BS", "heavy", 18, 6),
            ("SEAS-CS-BS", "I want a light schedule", 18, 5),
            ("CC-CS-BA", "", 18, 5),
            ("CC-CS-BA", "make it light", 18, 4),
            ("CC-CS-BA", "I prefer a heavy load", 18, 6),
            ("CC-CS-BA", "", 12, 4),
            ("SEAS-CS-BS", "", 12, None),
            ("SEAS-CS-BS", "heavy", 15, None),
        ):
            with self.subTest(major=major, phrase=phrase, ceiling=ceiling):
                inputs = request()
                inputs.profile = inputs.profile.model_copy(update={
                    "major": major, "max_credits": ceiling, **local_schedule_changes(phrase),
                })
                snapshot = fixture.model_copy(update={
                    "major": major, "demo": False, "sections": sections, "requirements": [],
                })
                result = PlanningWorkflow().run(inputs, snapshot)
                if count is None:
                    self.assertEqual(result.type, "blocked", result)
                    self.assertIn("RECOMMENDED_LOAD_UNAVAILABLE", result.codes)
                    self.assertIn("credit and availability limits", result.message)
                else:
                    self.assertEqual(result.type, "schedule_result", result)
                    self.assertEqual(count_courses(result.recommended.candidate.sections), count)
                    self.assertTrue(all(count_courses(item.candidate.sections) == count for item in result.alternatives))
        inputs = request()
        inputs.profile.course_count = 4
        result = PlanningWorkflow().run(inputs, fixture.model_copy(update={"demo": False}))
        self.assertIn("BELOW_RECOMMENDED_COURSE_COUNT", result.codes)

    def test_schedule_covers_multiple_interests_and_excludes_completed_course_aliases(self):
        fixture, inputs = demo_snapshot(), request()
        base = fixture.sections[0]
        cases = [
            ("CSOR W4231", "Analysis of Algorithms I"),
            ("ELEN E4830", "Image Processing and Computer Vision"),
            ("MECE E4602", "Introduction to Robotics"),
            ("COMS W4460", "Technology Entrepreneurship"),
            ("MATH UN2015", "Linear Algebra and Probability"),
            ("COMS W4800", "Computer Science Topics"),
            ("ECON UN1105", "Principles of Economics"),
        ]
        offered = []
        for i, (code, title) in enumerate(cases):
            meeting = base.meetings[0]
            offered.append(base.model_copy(update={
                "id": code, "course_id": code, "title": title, "prerequisites": [],
                "meetings": [meeting.model_copy(update={
                    "start": meeting.start + timedelta(days=i), "end": meeting.end + timedelta(days=i),
                })],
            }))
        inputs.profile.max_credits = 15
        inputs.profile.completed_courses = ["comsw4231"]
        inputs.profile.interests = ["robotics", "entrepreneurship"]
        snapshot = fixture.model_copy(update={"demo": False, "sections": offered, "requirements": [], "reviews": []})
        result = PlanningWorkflow().run(inputs, snapshot)
        self.assertEqual(result.type, "schedule_result", result)
        for item in (result.recommended, *result.alternatives):
            self.assertNotIn("CSOR W4231", {section.course_id for section in item.candidate.sections})
        courses = {section.course_id for section in result.recommended.candidate.sections}
        self.assertTrue({"ELEN E4830", "MECE E4602", "COMS W4460"} <= courses, courses)

    def test_custom_interests_use_evidence_without_registered_aliases(self):
        fixture, inputs = demo_snapshot(), request()
        template = fixture.sections[0]
        cases = (
            ("COMS W4991", "Interaction Lab", "Build tangible devices and evaluate haptics in user studies.", []),
            ("COMS W4992", "Databases for Geospatial Analysis", "", []),
            ("COMS W4993", "Data Systems", "Use image databases and information retrieval.", []),
            ("COMS W4994", "Humanities Seminar", "", ["curatorial", "practices"]),
            ("COMS W4996", "System Design", "", []),
            ("COMS W4997", "Software Studio", "", []),
        )
        offered = []
        for i, (code, title, description, catalog_terms) in enumerate(cases):
            meeting = template.meetings[0]
            offered.append(template.model_copy(update={
                "id": code, "course_id": code, "title": title, "description": description, "topics": [],
                "catalog_terms": catalog_terms, "prerequisites": [],
                "meetings": [meeting.model_copy(update={
                    "start": meeting.start + timedelta(days=i), "end": meeting.end + timedelta(days=i),
                })],
            }))
        self.assertEqual(interest_evidence(offered[0], "I want to learn about haptics"), "catalog topics")
        self.assertEqual(interest_evidence(offered[1], "geospatial database"), "course title")
        self.assertIsNone(interest_evidence(offered[2], "geospatial database"))
        self.assertEqual(interest_evidence(offered[3], "curatorial practice"), "catalog topics")
        self.assertIsNone(interest_evidence(offered[3], "robot navigation"))

        inputs.profile.max_credits = 15
        inputs.profile.interests = ["learning about haptics", "geospatial database", "curatorial practice"]
        inputs.profile.completed_courses = ["COMS W4993"]
        snapshot = fixture.model_copy(update={"demo": False, "sections": offered, "requirements": [], "reviews": []})
        result = PlanningWorkflow().run(inputs, snapshot)
        self.assertEqual(result.type, "schedule_result", result)
        picked = {section.course_id for section in result.recommended.candidate.sections}
        self.assertTrue({"COMS W4991", "COMS W4992", "COMS W4994"} <= picked)
        self.assertNotIn("COMS W4993", picked)

    def test_only_validator_and_evaluation_can_remove_candidates(self):
        workflow, inputs, snapshot = PlanningWorkflow(), request(), demo_snapshot()
        built, limited = workflow.scheduling.generate(workflow.preferences.order(inputs, snapshot), inputs)
        valid, rejected = workflow.validator.filter(built, inputs, snapshot)
        self.assertEqual(len(built), 10)
        self.assertGreater(len(valid), 1)
        self.assertTrue(any("SECTION_TIME_CONFLICT" in item.codes for item in rejected))
        contexts = workflow.teacher.enrich(valid, snapshot)
        self.assertEqual(set(contexts), {candidate.id for candidate in valid})
        result = workflow.run(inputs, snapshot)
        self.assertIsInstance(result, ScheduleResult)
        self.assertEqual(result.validated_count, len(valid))
        self.assertEqual(workflow.validator.errors(result.recommended.candidate, inputs, snapshot), [])
        self.assertEqual(result.recommended.score, max(
            workflow.evaluation.score(c, contexts[c.id], inputs, snapshot).score for c in valid
        ))

    def test_linked_lab_is_included_and_checked(self):
        workflow, inputs, snapshot = PlanningWorkflow(), request(), demo_snapshot()
        lecture = snapshot.sections[0]
        lecture.linked_section_ids = ["DEMO-LAB"]
        snapshot.sections.append(lecture.model_copy(update={
            "id": "DEMO-LAB", "credits": 0, "linked_section_ids": [], "meetings": [],
        }))
        candidates, _ = workflow.scheduling.generate(workflow.preferences.order(inputs, snapshot), inputs)
        with_lecture = next(c for c in candidates if lecture.id in {s.id for s in c.sections})
        self.assertIn("DEMO-LAB", {s.id for s in with_lecture.sections})
        broken = with_lecture.model_copy(update={
            "sections": [s for s in with_lecture.sections if s.id != "DEMO-LAB"]
        })
        self.assertIn("LINKED_SECTION_MISSING", workflow.validator.errors(broken, inputs, snapshot))

    def test_busy_block_is_hard(self):
        snapshot, inputs = demo_snapshot(), request()
        inputs.busy_blocks = [meeting for section in snapshot.sections for meeting in section.meetings]
        result = PlanningWorkflow().run(inputs, snapshot)
        self.assertEqual(result.type, "blocked")
        self.assertIn("CALENDAR_CONFLICT", result.codes)


class Api(unittest.TestCase):
    def test_email_draft_model_receives_course_and_instructor_context(self):
        result = SimpleNamespace(
            context_wrapper=SimpleNamespace(usage=SimpleNamespace(input_tokens=1, output_tokens=1)),
            final_output_as=lambda *args, **kwargs: EmailContent(
                subject="Dropping MATH UN2015", body="Dear Professor Someone Else,\n\nI plan to drop the course."
            ),
        )
        request = EmailRequest(to=["professor@example.edu"], purpose="Tell the professor I plan to drop the course.",
                               context=EmailContext(course_id="MATH UN2015", title="Linear Algebra and Probability",
                                                    instructor="BOTTA, TOMMASO M", action="drop"))
        with patch("planner.mail.Runner.run", new_callable=AsyncMock, return_value=result) as run:
            draft = asyncio.run(draft_email("test-model", request))
        payload = json.loads(run.await_args.args[1])
        self.assertEqual(payload["context"]["instructor"], "BOTTA, TOMMASO M")
        self.assertEqual(payload["context"]["action"], "drop")
        self.assertEqual(draft.content.subject, "Dropping MATH UN2015")
        self.assertTrue(draft.content.body.startswith("Dear Professor Botta,"))

    def setUp(self):
        self.app = create_app(router=ChatRouter(model=""))
        self.client = TestClient(self.app)
        self.user = uuid4()

    def enable_test_identity(self):
        self.app.dependency_overrides[identity] = lambda: self.user

    def test_missing_session_fails_closed(self):
        response = self.client.post("/v1/plans", json=request().model_dump(mode="json"))
        self.assertEqual(response.status_code, 401)

    def test_registration_examples_and_inline_email_route_without_model(self):
        app = create_app(router=ChatRouter(model="test-model"))
        self.addCleanup(app.state.store.close)
        app.dependency_overrides[identity] = lambda: self.user
        client = TestClient(app)

        def ask(message):
            response = client.post("/v1/chat/messages", json={
                "message": message, "client_message_id": str(uuid4()),
            })
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()["result"]

        with patch("planner.chat.Runner.run", new_callable=AsyncMock) as model:
            spring = ask("When does registration end?")
            self.assertIn("November 25, 2026", spring["message"])
            self.assertIn("January 29, 2027", spring["message"])
            self.assertTrue(any(item["url"].endswith("academic-calendar") for item in spring["citations"]))
            fall = ask("When does Fall 2027 registration end?")
            self.assertIn("April 16, 2027", fall["message"])
            self.assertIn("September 17, 2027", fall["message"])
            self.assertIn("don’t have verified", ask("When does Spring 2029 registration end?")["message"])
            draft = ask("Draft an email")
            self.assertTrue(draft["show_email_composer"])
            self.assertEqual(draft["message"], "")
            self.assertIsNone(draft["email_draft_id"])
            drop_draft = ask("Draft an email about dropping COMS W4170")
            self.assertEqual(drop_draft["message"], "")
            self.assertIn("dropping COMS W4170", drop_draft["email_purpose"])
            model.assert_not_awaited()
        self.assertEqual(app.state.store.for_owner("email_drafts", self.user), [])

    def test_drop_and_email_request_revises_schedule_and_drafts_the_right_message(self):
        from planner.storage import PlanRecord

        fixture = demo_snapshot()
        sections = list(fixture.sections)
        sections[3] = sections[3].model_copy(update={
            "course_id": "COMS W4170", "title": "USER INTERFACE DESIGN", "instructor": "CHILTON, LYDIA",
        })
        sections[7] = sections[7].model_copy(update={
            "course_id": "MATH UN2015", "title": "Linear Algebra and Probability", "instructor": "BOTTA, TOMMASO M",
        })
        snapshot = fixture.model_copy(update={"sections": sections})
        selected_sections = [sections[index] for index in (1, 2, 3, 6, 7)]
        inputs = request()
        inputs.profile.max_credits = 18
        original = Candidate(id="selected-ui-course", sections=selected_sections, credits=15)
        workflow = PlanningWorkflow()
        planned = workflow.run(inputs, snapshot)
        planned = planned.model_copy(update={"recommended": workflow.evaluation.score(
            original, workflow.teacher.enrich([original], snapshot)[original.id], inputs, snapshot,
        )})
        app = create_app(snapshot=snapshot, router=ChatRouter(model="test-model"))
        self.addCleanup(app.state.store.close)
        app.dependency_overrides[identity] = lambda: self.user
        app.state.store.put("plans", self.user, planned.plan_id,
                            PlanRecord(result=planned, selected=planned, inputs=inputs, snapshot=snapshot))
        with patch("planner.chat.Runner.run", new_callable=AsyncMock) as model:
            response = TestClient(app).post("/v1/chat/messages", json={
                "message": ("I want to drop a UI interface design. Can you drop the class, remove it from my "
                            "schedule, and then draft an email to the professor?"),
                "client_message_id": str(uuid4()),
            })
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result["result"]["type"], "schedule_result", result)
        self.assertNotIn("COMS W4170", [section["course_id"] for section in
                                          result["result"]["recommended"]["candidate"]["sections"]])
        self.assertTrue(result["follow_up"]["show_email_composer"])
        self.assertNotIn("email_subject", result["follow_up"])
        self.assertNotIn("email_body", result["follow_up"])
        self.assertEqual(result["follow_up"]["email_context"]["instructor"], "CHILTON, LYDIA")
        self.assertEqual(result["follow_up"]["email_context"]["action"], "drop")
        self.assertIn("plan to drop COMS W4170", result["follow_up"]["email_purpose"])
        self.assertIn("Dear Professor Chilton", result["follow_up"]["email_example"]["body"])
        next_message = TestClient(app).post("/v1/chat/messages", json={
            "message": "Can you draft an email to the professor?",
            "conversation_id": result["conversation_id"], "client_message_id": str(uuid4()),
        }).json()["result"]
        self.assertEqual(next_message["email_context"]["course_id"], "COMS W4170")
        self.assertEqual(next_message["email_context"]["action"], "drop")
        named = TestClient(app).post("/v1/chat/messages", json={
            "message": "Can you draft an email to my linear algebra and probability professor?",
            "conversation_id": result["conversation_id"], "client_message_id": str(uuid4()),
        }).json()["result"]
        self.assertEqual(named["message"], "")
        self.assertEqual(named["email_context"]["course_id"], "MATH UN2015")
        self.assertEqual(named["email_context"]["instructor"], "BOTTA, TOMMASO M")
        self.assertIsNone(named["email_context"]["action"])
        self.assertEqual(app.state.store.for_owner("email_drafts", self.user), [])
        model.assert_not_awaited()

    def test_current_schedule_reviews_and_one_class_changes_work_without_model(self):
        from planner.storage import PlanRecord

        fixture = demo_snapshot()
        codes = ("COMS W3157", "COMS W3261", "COMS W3203", "COMS W4170", "ECON GU4630",
                 "COMS W4111", "COMS W4721", "MATH UN2015")
        sections = [s.model_copy(update={"course_id": code}) for s, code in zip(fixture.sections, codes)]
        sections[1].instructor = "BOROWSKI, BRIAN S"
        selected_sections = [sections[i] for i in (1, 2, 5, 6, 7)]
        environment = sections[3].model_copy(update={
            "id": "environmental-elective", "course_id": "EESC UN1006",
            "title": "Earth, Environmental, and Climate Science",
        })
        snapshot = fixture.model_copy(update={"sections": [*sections, environment]})
        inputs = request()
        inputs.profile.max_credits = 18
        inputs.profile.preferred_courses = [environment.course_id]
        draft = PlanningWorkflow().run(inputs, snapshot)
        original = Candidate(id="synthetic-selected", sections=selected_sections, credits=15)
        workflow = PlanningWorkflow()
        draft = draft.model_copy(update={"recommended": workflow.evaluation.score(
            original, workflow.teacher.enrich([original], snapshot)[original.id], inputs, snapshot,
        )})
        router = ChatRouter(model="test-model")
        app = create_app(snapshot=snapshot, router=router)
        self.addCleanup(app.state.store.close)
        app.dependency_overrides[identity] = lambda: self.user
        app.state.store.put("plans", self.user, draft.plan_id,
                            PlanRecord(result=draft, inputs=inputs, snapshot=snapshot, selected=draft))
        client = TestClient(app)

        def ask(message, conversation_id=None):
            response = client.post("/v1/chat/messages", json={"message": message, "conversation_id": conversation_id,
                                                              "client_message_id": str(uuid4())})
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        with patch("planner.chat.Runner.run", new_callable=AsyncMock) as model:
            saved = ask("whats my schedule")["result"]
            self.assertTrue(saved["show_saved_schedule"])
            self.assertIn("COMS W3261", saved["message"])
            self.assertIn("Spring 2027", saved["message"])
            self.assertIn("New York time", saved["message"])
            instructor = ask("Who teaches COMS W3261?")["result"]["message"]
            self.assertIn("COMS W3261", instructor)
            self.assertNotIn("COMS W3203", instructor)
            question = ask("What are the reviews for this course?")
            self.assertIn("Which course", question["result"]["message"])
            review = ask("COMS W3261", question["conversation_id"])["result"]
            self.assertIn("matched review", review["message"])
            self.assertNotIn("Synthetic evidence", review["message"])
            self.assertFalse(any("COMS W4170" in source["title"] for source in review["citations"]))
            change = ask("Replace COMS W3261 with COMS W4170")["result"]
            self.assertEqual(change["type"], "schedule_result", change)
            proposed = change["recommended"]["candidate"]
            self.assertEqual({s["id"] for s in proposed["sections"]}, {s.id for s in selected_sections[1:]} | {sections[3].id})
            self.assertEqual(client.get("/v1/plans/selected").json()["selected_candidate_id"], original.id)
            blocked = ask("Replace COMS W3261 with COMS W9999")["result"]
            self.assertEqual(blocked["type"], "blocked")
            removed = ask("Delete COMS W3261")["result"]
            self.assertEqual(removed["type"], "schedule_result", removed)
            self.assertEqual({s["id"] for s in removed["recommended"]["candidate"]["sections"]},
                             {s.id for s in selected_sections[1:]})
            added = ask("Add another class because the course load isn't challenging enough")["result"]
            self.assertEqual(added["type"], "schedule_result", added)
            added_sections = {s["id"] for s in added["recommended"]["candidate"]["sections"]}
            self.assertEqual(len(added_sections), 6)
            self.assertTrue({s.id for s in selected_sections} < added_sections)
            combined = ask("i want to add another CS class what do you recommend? also how is brian browski as a professor")
            self.assertEqual(combined["result"]["type"], "message", combined)
            additions = [option["sections"][0]["course_id"] for option in combined["result"]["course_suggestions"]]
            self.assertEqual(set(additions), {"COMS W3157", "COMS W4170"})
            self.assertIn("Brian S Borowski", combined["follow_up"]["message"])
            self.assertIn("matched review", combined["follow_up"]["message"])
            for query in ("What CS courses can I add?", "What can I add in computer science?"):
                answer = ask(query)["result"]
                self.assertEqual({card["sections"][0]["course_id"] for card in answer["course_suggestions"]},
                                 {"COMS W3157", "COMS W4170"})
            advice = ask("What CS classes could I take instead of COMS W3261?")
            self.assertEqual(advice["result"]["replacement_course"], "COMS W3261")
            follow_up_drop = ask("Yeah I want to drop it", advice["conversation_id"])["result"]
            self.assertEqual(follow_up_drop["type"], "schedule_result", follow_up_drop)
            self.assertIn("Confirm to drop COMS W3261", follow_up_drop["revision_note"])
            self.assertEqual(client.get("/v1/plans/selected").json()["selected_candidate_id"], original.id)
            self.assertEqual(ask("How is Brian Browski as a professor?")["result"], combined["follow_up"])
            capped = ask("Add another CS class but keep it at most 15 credits. How is Brian Browski as a professor?")
            self.assertEqual(capped["result"]["type"], "blocked", capped)
            self.assertIn("15 of 15", capped["result"]["suggested_change"])
            self.assertIn("Brian S Borowski", capped["follow_up"]["message"])
            self.assertIn("Which class", ask("Help me swap a class")["result"]["message"])
            selection = client.post(f"/v1/plans/{change['plan_id']}/selection", json={"candidate_id": proposed["id"],
                                      "expected_revision": 0, "idempotency_key": str(uuid4())})
            self.assertEqual(selection.status_code, 200, selection.text)
            self.assertEqual(client.get("/v1/plans/selected").json()["selected_candidate_id"], proposed["id"])
            model.assert_not_awaited()

    def test_suggestions_only_show_open_sections_that_fit_saved_classes_and_availability(self):
        from planner.storage import PlanRecord

        snapshot = demo_snapshot()
        inputs = request()
        inputs.profile.max_credits = 21
        workflow = PlanningWorkflow()
        result = workflow.run(inputs, snapshot)
        schedule = result.recommended.candidate
        base = schedule.sections[0]
        busy = snapshot.sections[6].meetings
        inputs.google_calendar_ids = ["primary"]
        free = [meeting.model_copy(update={"start": meeting.start.replace(hour=19), "end": meeting.end.replace(hour=20)})
                for meeting in base.meetings]
        fitting = base.model_copy(update={
            "id": "fits", "course_id": "COMS W4991", "title": "Applied CS", "meetings": free,
            "instructor": "Example Teacher", "description": "Build and test a software project.",
        })
        sections = [
            fitting,
            fitting.model_copy(update={"id": "overlap", "course_id": "COMS W4992", "meetings": base.meetings}),
            fitting.model_copy(update={"id": "calendar", "course_id": "COMS W4993", "meetings": busy}),
            fitting.model_copy(update={"id": "closed", "course_id": "COMS W4994", "status": "closed"}),
            fitting.model_copy(update={"id": "linked", "course_id": "COMS W4995", "linked_section_ids": ["lab"]}),
            fitting.model_copy(update={"id": "lab", "course_id": "COMS W4995", "credits": 0, "meetings": busy}),
            fitting.model_copy(update={"id": "prereq", "course_id": "COMS W4996", "prerequisites": [["COMS W9999"]]}),
            fitting.model_copy(update={"id": "unknown", "course_id": "COMS W4997", "meetings": None}),
            fitting.model_copy(update={"id": "cap", "course_id": "COMS W4998", "credits": 20}),
        ]
        review = Review(section_id=fitting.id, fit=.8, heavy=True, teaching_styles=["clear explanations"],
                        summary="Synthetic review", provider_instructor_name="Example Teacher",
                        source=Citation(id="review", kind="review", url="https://culpa.info/course/4758", title="CULPA"))
        snapshot = snapshot.model_copy(update={"sections": [*schedule.sections, *sections], "reviews": [review]})
        app = create_app(snapshot=snapshot, router=ChatRouter(model="test-model"))
        self.addCleanup(app.state.store.close)
        app.dependency_overrides[identity] = lambda: self.user
        app.state.store.put("plans", self.user, result.plan_id,
                            PlanRecord(result=result, inputs=inputs, snapshot=snapshot, selected=result))
        client = TestClient(app)
        query = "I want to take another course. Do you have any suggestions that align with my calendar and my preferences?"
        with patch("planner.chat.Runner.run", new_callable=AsyncMock) as model, \
             patch("planner.api.GoogleCalendar.busy", new_callable=AsyncMock, return_value=busy) as calendar:
            response = client.post("/v1/chat/messages", json={"message": query, "client_message_id": str(uuid4())})
            model.assert_not_awaited()
            calendar.assert_awaited_once_with(self.user, inputs.term, ["primary"])
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()["result"]
        self.assertIn("connected calendar", result["message"])
        self.assertEqual([card["sections"][0]["id"] for card in result["course_suggestions"]], ["fits"])
        card = result["course_suggestions"][0]
        self.assertEqual(card["sections"][0]["description"], fitting.description)
        self.assertIn("4.0/5", card["review_summary"])
        self.assertIn("clear explanations", card["review_summary"])
        self.assertIn("heavy", card["review_summary"])
        self.assertIn("culpa.info", card["review_source"]["url"])
        self.assertEqual(client.get("/v1/plans/selected").json()["selected_candidate_id"], schedule.id)

    def test_course_chat_answers_the_business_browse_and_cs_replacement_questions(self):
        from planner.storage import PlanRecord

        fixture, inputs = demo_snapshot(), request()
        workflow = PlanningWorkflow()
        result = workflow.run(inputs, fixture)
        base, ui, *rest = result.recommended.candidate.sections
        advanced = base.model_copy(update={"course_id": "COMS W3157", "title": "Advanced Programming", "credits": 4})
        ui = ui.model_copy(update={"course_id": "COMS W4170", "title": "User Interface Design"})
        ai = advanced.model_copy(update={"id": "ai", "course_id": "COMS W4701", "title": "Artificial Intelligence", "credits": 3})
        business = ai.model_copy(update={
            "id": "business", "course_id": "BUSI UN3021", "title": "Marketing Management",
            "source": Citation(id="test-business-section", kind="section", title="Marketing Management",
                               url="https://courses.business.columbia.edu/B3021"),
        })
        core = fixture.requirements[0].model_copy(update={
            "courses": ["COMS W3157"], "count": 1,
            "source": Citation(id="test-cs-core", kind="requirement", title="Computer Science Core"),
        })
        inputs.profile.max_credits = 13
        inputs.profile.preferred_courses = [business.course_id]
        schedule = Candidate(id="selected-with-ap", sections=[advanced, ui, *rest], credits=13)
        snapshot = fixture.model_copy(update={"sections": [*schedule.sections, ai, business], "requirements": [core]})
        result = result.model_copy(update={"recommended": workflow.evaluation.score(
            schedule, workflow.teacher.enrich([schedule], snapshot)[schedule.id], inputs, snapshot,
        )})
        app = create_app(snapshot=snapshot, router=ChatRouter(model="test-model"))
        self.addCleanup(app.state.store.close)
        app.dependency_overrides[identity] = lambda: self.user
        app.state.store.put("plans", self.user, result.plan_id,
                            PlanRecord(result=result, inputs=inputs, snapshot=snapshot, selected=result))
        client = TestClient(app)

        def ask(message):
            response = client.post("/v1/chat/messages", json={"message": message, "client_message_id": str(uuid4())})
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()["result"]

        with patch("planner.chat.Runner.run", new_callable=AsyncMock) as model:
            catalog = ask("what are some classes in the business school")
            self.assertIn("Marketing Management", catalog["message"])
            self.assertIn("your User Interface Design", catalog["message"])
            self.assertIn("overlap COMS W3157", catalog["message"])
            self.assertIn("senior standing", catalog["message"])
            self.assertTrue(any("cross-registration" in (source["url"] or "") for source in catalog["citations"]))
            addition = ask("what other cs class do you recommend")
            self.assertEqual(addition["course_suggestions"], [])
            self.assertIn("13-credit cap", addition["message"])
            self.assertIn("would bring your plan to 16 credits", addition["message"])
            self.assertIn("COMS W4701", addition["message"])
            for query in (
                "i want to remove advanced programming, what class you recommedn replacing it with",
                "instead of advanced programming what classes could i take?",
                "instead of advanced programming what cs classes could i take?",
                "what can I take instead of advanced programming?",
                "if i wanted to drop advanced programming what could i replace it with",
            ):
                with self.subTest(query=query):
                    answer = ask(query)
                    self.assertEqual(answer["type"], "message", answer)
                    self.assertEqual(answer["replacement_course"], "COMS W3157")
                    self.assertIn("leave 9 credits", answer["message"])
                    self.assertEqual([card["sections"][0]["course_id"] for card in answer["course_suggestions"]],
                                     ["COMS W4701"])
                    self.assertIn("12 credits with this option", answer["course_suggestions"][0]["fit_reason"])
                    self.assertIn("Computer Science Core", answer["course_suggestions"][0]["fit_reason"])
            proposal = ask("Replace COMS W3157 with COMS W4701")
            self.assertEqual(proposal["type"], "schedule_result", proposal)
            self.assertEqual({s["id"] for s in proposal["recommended"]["candidate"]["sections"]},
                             {ai.id, ui.id, *(s.id for s in rest)})
            self.assertEqual(client.get("/v1/plans/selected").json()["selected_candidate_id"], schedule.id)
            model.assert_not_awaited()

    def test_cs_alternative_uses_current_profile_instead_of_plan_history(self):
        from planner.storage import PlanRecord

        fixture, old_inputs = demo_snapshot(), request()
        old_inputs.profile.interests = ["AI"]
        result = PlanningWorkflow().run(old_inputs, fixture)
        current = result.recommended.candidate
        base = current.sections[0]
        meeting = base.meetings[0]
        options = [
            base.model_copy(update={
                "id": code, "course_id": code, "title": title, "prerequisites": [],
                "meetings": [meeting.model_copy(update={
                    "start": meeting.start + timedelta(days=12), "end": meeting.end + timedelta(days=12),
                })],
            })
            for code, title in (("CSOR W4231", "Analysis of Algorithms I"),
                                ("COMS W4701", "Artificial Intelligence"), ("COMS W4733", "Computational Robotics"))
        ]
        snapshot = fixture.model_copy(update={"sections": [*fixture.sections, *options]})
        app = create_app(snapshot=snapshot, router=ChatRouter(model="test-model"))
        self.addCleanup(app.state.store.close)
        app.dependency_overrides[identity] = lambda: self.user
        app.state.store.put("plans", self.user, result.plan_id,
                            PlanRecord(result=result, inputs=old_inputs, snapshot=snapshot, selected=result))
        client = TestClient(app)
        valid = client.put("/v1/profile", json={
            "school": "SEAS", "major": "CS", "year": 4, "term": fixture.term, "graduation_term": "2029-spring",
            "max_credits": 15, "interests": ["robotics"], "completed_course_codes": ["COMS W4231", "COMS W4701"],
        })
        self.assertEqual(valid.status_code, 200, valid.text)

        with patch("planner.api.contextual_guidance", new_callable=AsyncMock) as inference:
            response = client.post("/v1/chat/messages", json={
                "message": "whats a good alternative cs class", "client_message_id": str(uuid4()),
            })
        self.assertEqual(response.status_code, 200, response.text)
        answer = response.json()["result"]
        self.assertEqual([card["sections"][0]["course_id"] for card in answer["course_suggestions"]], ["COMS W4733"])
        self.assertIn("your interest in robotics", answer["course_suggestions"][0]["fit_reason"])
        inference.assert_not_awaited()

    def test_who_is_teaching_by_title_uses_the_selected_section_and_culpa(self):
        from planner.storage import PlanRecord

        snapshot = demo_snapshot()
        snapshot.demo = False
        selected_section = snapshot.sections[0].model_copy(update={
            "course_id": "COMS W3157", "title": "Advanced Programming", "instructor": "Brian Borowski",
        })
        other_section = snapshot.sections[1].model_copy(update={
            "course_id": "COMS W3157", "title": "Advanced Programming", "instructor": "Another Instructor",
        })
        snapshot.sections[:2] = [selected_section, other_section]
        snapshot.reviews = []
        inputs = request()
        inputs.profile.max_credits = 15
        workflow = PlanningWorkflow()
        result = workflow.run(inputs, snapshot)
        candidate = Candidate(id="saved-section", sections=[selected_section], credits=3)
        result.recommended = workflow.evaluation.score(
            candidate, workflow.teacher.enrich([candidate], snapshot)[candidate.id], inputs, snapshot,
        )
        app = create_app(snapshot=snapshot, router=ChatRouter(model="test-model"))
        self.addCleanup(app.state.store.close)
        app.dependency_overrides[identity] = lambda: self.user
        app.state.store.put("plans", self.user, result.plan_id,
                            PlanRecord(result=result, inputs=inputs, snapshot=snapshot, selected=result))
        client = TestClient(app)
        review = Review(
            section_id=selected_section.id, summary="Synthetic review for the selected instructor.",
            source=Citation(id="culpa-fixture", title="CULPA review", kind="review", url="https://culpa.info/course/4758"),
        )

        def ask(message, conversation_id=None):
            response = client.post("/v1/chat/messages", json={"message": message, "conversation_id": conversation_id,
                                                              "client_message_id": str(uuid4())})
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        with patch("planner.api.fetch_reviews", new_callable=AsyncMock, return_value=([review], [])) as fetch, \
             patch("planner.chat.Runner.run", new_callable=AsyncMock) as triage, \
             patch("planner.api.search_public", new_callable=AsyncMock) as web:
            first = ask("Who's teaching advanced programming, and how is that professor?")
            self.assertIn("COMS W3157 · Advanced Programming · Brian Borowski", first["result"]["message"])
            self.assertIn("matched student review", first["result"]["message"])
            self.assertNotIn("Synthetic review", first["result"]["message"])
            self.assertNotIn("Another Instructor", first["result"]["message"])
            self.assertEqual(fetch.await_args.args[1], [selected_section])
            self.assertIn("https://culpa.info/course/4758", [s["url"] for s in first["result"]["citations"]])
            ratings = [review.model_copy(update={"fit": .8, "heavy": True}),
                       review.model_copy(update={"fit": 1, "heavy": True, "source": review.source.model_copy(update={"id": "second"})})]
            fetch.return_value = (ratings, [])
            screenshot = ask("How is the advanced programming professor? Do you recommend?")["result"]
            self.assertIn("Advanced Programming · Brian Borowski", screenshot["message"])
            self.assertIn("4.5/5", screenshot["message"])
            self.assertIn("heavy", screenshot["message"])
            self.assertIn("shortlist", screenshot["message"])
            self.assertNotIn("Another Instructor", screenshot["message"])
            self.assertEqual(fetch.await_args.args[1], [selected_section])
            missing_title = ask("How is the Impossible Course professor?", first["conversation_id"])["result"]
            self.assertIn("Impossible Course", missing_title["message"])
            self.assertNotIn("Brian Borowski", missing_title["message"])
            fetch.return_value = ([], ["Provider unavailable"])
            follow_up = ask("How is that professor?", first["conversation_id"])["result"]
            self.assertIn("Brian Borowski", follow_up["message"])
            self.assertIn("No matched reviews", follow_up["message"])
            triage.assert_not_awaited()
            web.assert_not_awaited()

    def test_planning_still_works_when_model_classification_is_invalid(self):
        router = ChatRouter(model="test-model")
        app = create_app(router=router)
        self.addCleanup(app.state.store.close)
        app.dependency_overrides[identity] = lambda: self.user
        client = TestClient(app)

        def send(message):
            return client.post("/v1/chat/messages", json={"message": message, "client_message_id": str(uuid4())})

        async def invalid_output(*args):
            return ChatIntent.model_validate({"action": "invalid"})

        with patch.object(router, "_classify", new=AsyncMock(side_effect=invalid_output)) as classify:
            bare = send("Plan my schedule")
            self.assertEqual(bare.status_code, 200)
            self.assertEqual(bare.json()["result"]["type"], "needs_input")
            classify.assert_not_awaited()
            detailed = send("Plan my schedule for Spring 2027. I'm a sophomore studying CS.")
            self.assertEqual(detailed.status_code, 200)
            self.assertEqual(detailed.json()["result"]["fields"], ["completed_courses", "graduation_term"])
            classify.assert_awaited_once()
        self.assertIsNone(ChatIntent.model_validate({"action": "planning"}).major)

    def test_live_selection_rejects_a_section_closed_since_the_plan_was_generated(self):
        snapshot = demo_snapshot().model_copy(update={"demo": False})
        app = create_app(live=True, router=ChatRouter(model=""))
        app.dependency_overrides[identity] = lambda: self.user
        with TestClient(app) as client, patch("planner.sources.LivePlanner.load_snapshot", new_callable=AsyncMock) as load:
            load.return_value = snapshot
            inputs = request()
            inputs.profile.max_credits = 15
            draft = client.post("/v1/plans", json=inputs.model_dump(mode="json")).json()
            self.assertEqual(draft["type"], "schedule_result")
            candidate = draft["recommended"]["candidate"]
            closed_id = candidate["sections"][0]["id"]
            load.return_value = snapshot.model_copy(update={
                "id": "updated-catalog",
                "sections": [s.model_copy(update={"status": "closed"}) if s.id == closed_id else s
                             for s in snapshot.sections],
            })
            response = client.post(f"/v1/plans/{draft['plan_id']}/selection", json={
                "candidate_id": candidate["id"], "expected_revision": 0, "idempotency_key": str(uuid4()),
            })
            self.assertEqual(response.status_code, 409, response.text)
            self.assertIsNone(client.get("/v1/plans/selected").json())

    def test_guest_style_intake_accepts_completed_courses_and_graduation_over_multiple_turns(self):
        self.enable_test_identity()
        conversation = {}

        def chat(message):
            response = self.client.post("/v1/chat/messages", json={
                "message": message, "client_message_id": str(uuid4()), **conversation,
            })
            self.assertEqual(response.status_code, 200, response.text)
            data = response.json()
            conversation["conversation_id"] = data["conversation_id"]
            return data["result"]

        self.assertEqual(chat("i want to create a schedule")["fields"],
                         ["major", "year", "completed_courses", "graduation_term"])
        self.assertEqual(chat("SEAS, computer science, year 2")["fields"], ["completed_courses", "graduation_term"])
        self.assertEqual(chat("I haven't completed COMS W3157.")["fields"], ["completed_courses", "graduation_term"])
        self.assertEqual(chat("I've completed COMS W1004 and COMS W3134.")["fields"], ["graduation_term"])
        plan = chat("I graduate in Spring 2029.")
        self.assertEqual(plan["type"], "schedule_result")
        stored = self.app.state.store.get("plans", self.user, plan["plan_id"])
        self.assertEqual(stored.inputs.term, "2027-spring")
        self.assertEqual(stored.inputs.profile.graduation_term, "2029-spring")
        self.assertEqual(stored.inputs.profile.completed_courses, ["COMS W1004", "COMS W3134"])

        conversation.clear()
        first = chat("Plan a schedule for Spring 2027. I'm a SEAS CS freshman. I haven't completed any courses.")
        self.assertEqual(first["fields"], ["graduation_term"])
        plan = chat("Spring 2030")
        self.assertEqual(plan["type"], "schedule_result")
        stored = self.app.state.store.get("plans", self.user, plan["plan_id"])
        self.assertEqual(stored.inputs.profile.completed_courses, [])
        self.assertEqual(stored.inputs.profile.graduation_term, "2030-spring")
        self.assertEqual(stored.inputs.term, "2027-spring")

    def test_asking_for_next_semester_does_not_silently_use_saved_profile_term(self):
        self.enable_test_identity()
        self.client.put("/v1/profile", json={
            "school": "SEAS", "major": "Computer Science", "term": "2027-spring", "graduation_term": "2029-spring",
            "year": 2, "max_credits": 18,
        })
        response = self.client.post("/v1/chat/messages", json={
            "message": "Make a schedule for next semester", "client_message_id": str(uuid4()),
        }).json()
        self.assertEqual(response["result"]["fields"], ["term"])
        self.assertIsNone(self.client.get("/v1/plans/selected").json())
        reply = self.client.post("/v1/chat/messages", json={
            "message": "Spring 2027", "client_message_id": str(uuid4()),
            "conversation_id": response["conversation_id"],
        }).json()
        self.assertEqual(reply["result"]["type"], "schedule_result")

    def test_chat_selection_and_repair_are_owner_scoped_and_versioned(self):
        self.enable_test_identity()
        initial = self.client.post("/v1/chat/messages", json={
            "message": "Make a schedule", "client_message_id": str(uuid4())
        }).json()
        self.assertEqual(initial["result"]["type"], "needs_input")
        turn = {"message": "Use these preferences", "client_message_id": str(uuid4()),
                "conversation_id": initial["conversation_id"],
                "plan_input": request().model_dump(mode="json")}
        result = self.client.post("/v1/chat/messages", json=turn).json()["result"]
        self.assertEqual(result, self.client.post("/v1/chat/messages", json=turn).json()["result"])
        url = "/v1/plans/" + result["plan_id"]
        candidate = result["recommended"]["candidate"]
        approval = {"candidate_id": candidate["id"], "expected_revision": 0,
                    "idempotency_key": str(uuid4())}
        owner = self.user
        self.user = uuid4()
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url + "/selection", json=approval).status_code, 404)
        self.user = owner
        selected = self.client.post(url + "/selection", json=approval)
        self.assertEqual(selected.status_code, 200)
        self.assertEqual(selected.json(), self.client.post(url + "/selection", json=approval).json())
        closed = candidate["sections"][0]["id"]
        proposed = self.client.post(url + "/repair", json={
            "expected_revision": 1, "unavailable_section_ids": [closed]
        })
        self.assertEqual(proposed.status_code, 200, proposed.text)
        view = proposed.json()
        self.assertEqual(view["selected_candidate_id"], candidate["id"])
        repaired = view["pending_repair"]["recommended"]["candidate"]
        self.assertNotIn(closed, {section["id"] for section in repaired["sections"]})
        repair_approval = {"candidate_id": repaired["id"], "expected_revision": 1,
                           "idempotency_key": str(uuid4())}
        self.assertEqual(self.client.post(url + "/selection", json=repair_approval).status_code, 409)
        repair_approval["expected_revision"] = view["revision"]
        applied = self.client.post(url + "/selection", json=repair_approval).json()
        self.assertEqual(applied["selected_candidate_id"], repaired["id"])
        self.assertIsNone(applied["pending_repair"])

    def test_selected_plan_routes_to_semester_unless_student_requests_new_plan(self):
        self.enable_test_identity()
        created = self.client.post("/v1/plans", json=request().model_dump(mode="json")).json()
        chosen = created["recommended"]["candidate"]["id"]
        response = self.client.post(f"/v1/plans/{created['plan_id']}/selection", json={
            "candidate_id": chosen, "expected_revision": 0, "idempotency_key": str(uuid4()),
        })
        self.assertEqual(response.status_code, 200)
        for query in ("I want to manage my courses", "Show my schedule", "What classes am I taking?"):
            response = self.client.post("/v1/chat/messages", json={
                "message": query, "client_message_id": str(uuid4()),
            })
            self.assertIn("Your saved plan totals", response.json()["result"]["message"])
            trace = self.app.state.store.get("traces", self.user, response.headers["X-Planner-Run-ID"])
            stages = [step["name"] for step in trace["steps"] if step["kind"] == "agent"]
            self.assertEqual(stages, ["Planner Triage and Preferences", "Course Assistant"])
        response = self.client.post("/v1/chat/messages", json={
            "message": "Build a new schedule for next semester", "client_message_id": str(uuid4()),
        })
        self.assertEqual(response.json()["result"]["type"], "needs_input")

    def test_guest_compound_drop_without_a_saved_schedule_still_writes_an_email(self):
        app = create_app(snapshot=demo_snapshot(), guest_mode=True)
        self.addCleanup(app.state.store.close)
        app.dependency_overrides[identity] = lambda: self.user
        queries = (
            "I want to drop discrete math. Write me an  email to professor and remove it from my Google Calendar.",
            "Please drop discrete math, then draft an email to my professor and update my Google Calendar.",
        )
        with patch("planner.api.remove_schedule_events", new_callable=AsyncMock) as remove:
            for message in queries:
                response = TestClient(app).post("/v1/chat/messages", json={
                    "message": message, "client_message_id": str(uuid4()),
                })
                self.assertEqual(response.status_code, 200, response.text)
                result = response.json()
                self.assertIn("Select your current schedule", result["result"]["message"])
                self.assertIn("signed-in account", result["follow_up"]["message"])
                example = result["follow_up"]["email_example"]
                self.assertEqual(example["subject"], "Dropping Discrete math")
                self.assertIn("I plan to drop Discrete math", example["body"])
                self.assertNotIn("Google Calendar", example["body"])
            remove.assert_not_awaited()

    def test_explicit_follow_up_about_a_proposal_uses_it_instead_of_the_saved_plan(self):
        from planner.storage import Conversation, PlanRecord

        self.enable_test_identity()
        inputs = request()
        snapshot = demo_snapshot()
        selected = PlanningWorkflow().run(inputs, snapshot)
        selected.recommended.rationale = ["Rationale for the saved plan."]
        proposal = PlanningWorkflow().run(inputs, snapshot)
        proposal.recommended.rationale = ["Rationale for the proposal."]
        store = self.app.state.store
        store.put("plans", self.user, selected.plan_id,
                  PlanRecord(result=selected, selected=selected, inputs=inputs, snapshot=snapshot))
        store.put("active_plan", self.user, "current", selected.plan_id)
        store.put("plans", self.user, proposal.plan_id, PlanRecord(result=proposal, inputs=inputs, snapshot=snapshot))
        conversation_id = uuid4()
        store.put("conversations", self.user, conversation_id, Conversation(plan_id=proposal.plan_id))

        for query, expected in [
            ("Why did you choose these classes in this proposal?", "Rationale for the proposal."),
            ("Why did you choose these classes in my saved schedule?", "Rationale for the saved plan."),
        ]:
            response = self.client.post("/v1/chat/messages", json={
                "message": query, "conversation_id": str(conversation_id), "client_message_id": str(uuid4()),
            })
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["result"]["message"], expected)

    def test_active_selection_restores_and_accepts_a_validated_alternative(self):
        self.enable_test_identity()
        profile = request().model_dump(mode="json")
        first = self.client.post("/v1/plans", json=profile).json()
        newer = self.client.post("/v1/plans", json=profile).json()
        self.assertIsNone(self.client.get("/v1/plans/selected").json())

        def approval(candidate, revision):
            return {"candidate_id": candidate["id"], "expected_revision": revision, "idempotency_key": str(uuid4())}

        newer_path = f"/v1/plans/{newer['plan_id']}/selection"
        self.assertEqual(self.client.post(newer_path, json=approval(newer["recommended"]["candidate"], 0)).status_code, 200)
        first_path = f"/v1/plans/{first['plan_id']}/selection"
        original = first["recommended"]["candidate"]
        self.assertEqual(self.client.post(first_path, json=approval(original, 0)).status_code, 200)
        restored = self.client.get("/v1/plans/selected")
        self.assertEqual(restored.headers["cache-control"], "private, no-store")
        self.assertEqual(restored.json()["plan"]["plan_id"], first["plan_id"])

        alternative = first["alternatives"][0]["candidate"]
        change = approval(alternative, restored.json()["revision"])
        changed = self.client.post(first_path, json=change)
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(changed.json()["selected_candidate_id"], alternative["id"])
        self.assertEqual(self.client.get("/v1/plans/selected").json(), changed.json())
        self.assertEqual(self.client.post(first_path, json=change).json(), changed.json())
        self.assertEqual(self.client.post(first_path, json=approval(original, 1)).status_code, 409)
        self.assertIn(original["id"], {item["candidate"]["id"] for item in changed.json()["plan"]["alternatives"]})
        self.user = uuid4()
        self.assertIsNone(self.client.get("/v1/plans/selected").json())
        self.assertEqual(self.client.post(first_path, json=change).status_code, 404)

    def test_explicit_management_stays_in_semester_even_when_model_suggests_planning(self):
        self.app = create_app(router=ChatRouter(model="test-model"))
        self.client = TestClient(self.app)
        self.enable_test_identity()

        async def fake_run(agent, payload, **kwargs):
            self.assertFalse(json.loads(payload)["has_selected_plan"])
            output = agent.output_type.model_validate({
                **dict.fromkeys(agent.output_type.model_fields),
                "action": "planning", "policy_ids": [],
            })
            result = type("RunResult", (), {"final_output_as": lambda *a, **kw: output})
            return result()

        with patch("planner.chat.Runner.run", new=AsyncMock(side_effect=fake_run)):
            response = self.client.post("/v1/chat/messages", json={
                "message": "I already chose my courses. Help me manage them.",
                "client_message_id": str(uuid4()),
            })
        self.assertIn("no selected schedule", response.json()["result"]["message"])
        trace = self.app.state.store.get("traces", self.user, response.headers["X-Planner-Run-ID"])
        triage = next(step for step in trace["steps"] if step["name"] == "Planner Triage and Preferences")
        self.assertEqual(triage["metadata"]["route"], "semester")

    def test_policy_answers_only_use_snapshot_records(self):
        self.enable_test_identity()
        posted = self.client.post("/v1/chat/messages", json={
            "message": "I need help with a waiver", "client_message_id": str(uuid4())
        })
        response = posted.json()["result"]
        self.assertEqual([source["id"] for source in response["citations"]], ["demo-policy-program"])
        self.assertIn("illustrative", response["message"])
        trace = self.app.state.store.get("traces", self.user, posted.headers["X-Planner-Run-ID"])
        self.assertIn("Academic Research Agent", {step["name"] for step in trace["steps"]})

    def test_academic_research_prefers_catalog_and_can_search_without_private_context(self):
        fixture = demo_snapshot()
        fixture.sections[0] = fixture.sections[0].model_copy(update={
            "course_id": "COMS W3134", "title": "Data Structures in Java",
            "description": "Studies lists, trees, graphs and hashing.",
        })
        fixture.reviews = [Review(source=Citation(id="review:3134", kind="review", title="Course review"),
                                  section_id=fixture.sections[0].id, summary="Helpful instructor and heavy projects.",
                                  heavy=True)]
        app = create_app(snapshot=fixture, router=ChatRouter(model="test-model"))
        self.addCleanup(app.state.store.close)
        app.dependency_overrides[identity] = lambda: self.user
        client = TestClient(app)

        def ask(message):
            response = client.post("/v1/chat/messages", json={"message": message, "client_message_id": str(uuid4())})
            self.assertEqual(response.status_code, 200, response.text)
            trace = client.get(f"/v1/traces/{response.headers['X-Planner-Run-ID']}").json()
            return response.json()["result"], {step["name"] for step in trace["steps"]}

        official = "https://bulletin.columbia.edu/columbia-college/departments-instruction/computer-science/"
        answer = SimpleNamespace(output_text="The bulletin describes the published course content.", output=[
            SimpleNamespace(type="message", content=[SimpleNamespace(type="output_text", annotations=[
                SimpleNamespace(type="url_citation", title="Columbia Bulletin", url=official),
                SimpleNamespace(type="url_citation", title="Unapproved site", url="https://example.invalid/course"),
            ])]),
        ])
        openai = MagicMock()
        web = AsyncMock(return_value=answer)
        openai.return_value.__aenter__.return_value.responses.create = web
        with patch("planner.assistant_research.AsyncOpenAI", openai), patch("planner.chat.Runner.run", new_callable=AsyncMock) as triage:
            facts, stages = ask("What is COMS W3134 about?")
            self.assertIn("trees", facts["message"])
            self.assertIn("Academic Research Agent", stages)
            self.assertNotIn("Course Assistant", stages)
            self.assertNotIn("Scheduling Agent", stages)
            web.assert_not_awaited()
            reviews, stages = ask("Reviews for COMS W3134?")
            self.assertIn("matched review", reviews["message"])
            self.assertEqual([item["id"] for item in reviews["citations"]], ["review:3134"])
            self.assertIn("Academic Research Agent", stages)
            result, stages = ask("Look up the syllabus for COMS W3134. My email is sample@example.com.")
            self.assertEqual([item["url"] for item in result["citations"]], [official])
            self.assertIn("Search public Columbia sources", stages)
            self.assertIn("Academic Research Agent", stages)
            self.assertNotIn("Scheduling Agent", stages)
            self.assertIn("COMS W3134", web.await_args.kwargs["input"])
            self.assertNotIn("sample@example.com", web.await_args.kwargs["input"])
            self.assertEqual(web.await_args.kwargs["tools"][0]["type"], "web_search")
            notice, stages = ask("How do I drop COMS W3134?")
            self.assertEqual(notice["type"], "message")
            self.assertIn("Academic Research Agent", stages)
            self.assertNotIn("Scheduling Agent", stages)
            triage.assert_not_awaited()


    def test_model_cannot_access_tools_or_create_policy_records(self):
        self.enable_test_identity()
        self.app = create_app(router=ChatRouter(model="test-model"))
        self.client = TestClient(self.app)
        self.enable_test_identity()

        async def fake_run(agent, payload, **kwargs):
            self.assertFalse(agent.tools)
            self.assertTrue(kwargs["run_config"].tracing_disabled)
            output = agent.output_type.model_validate({
                **dict.fromkeys(agent.output_type.model_fields),
                "action": "policy", "policy_ids": ["unregistered-policy"],
            })
            result = type("RunResult", (), {"final_output_as": lambda *a, **kw: output})
            return result()

        with patch("planner.chat.Runner.run", new=AsyncMock(side_effect=fake_run)):
            answer = self.client.post("/v1/chat/messages", json={
                "message": "Use an unregistered policy record", "client_message_id": str(uuid4()),
            })
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(answer.json()["result"]["citations"], [])


    def test_trace_api_returns_recorded_context_to_owner_only(self):
        self.enable_test_identity()
        response = self.client.post("/v1/plans", json=request().model_dump(mode="json"))
        run_id = response.headers["X-Planner-Run-ID"]
        report = self.client.get(f"/v1/traces/{run_id}").json()
        preferences = next(step for step in report["steps"] if step["name"] == "Preferences Agent")
        self.assertEqual(preferences["context"]["term"], "2027-spring")
        self.assertNotIn("completed_courses", preferences["context"])
        self.assertEqual(self.client.get("/v1/traces").json()[0]["run_id"], run_id)
        self.user = uuid4()
        self.assertEqual(self.client.get(f"/v1/traces/{run_id}").status_code, 404)
        self.assertEqual(self.client.get("/v1/traces").json(), [])

    def test_sqlite_reopens_saved_conversation_plan_and_trace(self):
        with TemporaryDirectory() as directory:
            db = Path(directory) / "planner.sqlite3"
            query = {"message": "synthetic prompt should stay out of traces",
                     "client_message_id": str(uuid4()), "plan_input": request().model_dump(mode="json")}
            trace_dir = Path(directory) / "traces"
            first = create_app(router=ChatRouter(model=""), db_path=db, trace_dir=trace_dir)
            first.dependency_overrides[identity] = lambda: self.user
            with TestClient(first) as client:
                reply = client.post("/v1/chat/messages", json=query)
            run = reply.headers["X-Planner-Run-ID"]
            plan = reply.json()["result"]["plan_id"]
            conversation = reply.json()["conversation_id"]
            first.state.store.close()
            second = create_app(router=ChatRouter(model=""), db_path=db)
            second.dependency_overrides[identity] = lambda: self.user
            try:
                trace = second.state.store.get("traces", self.user, run)
                self.assertEqual(json.loads((trace_dir / f"{run}.json").read_text()), trace)
                names = {step["name"] for step in trace["steps"]}
                self.assertTrue({"Scheduling Agent", "Teacher Agent", "Evaluation Agent", "Validator"} <= names)
                self.assertNotIn(query["message"], json.dumps(trace))
                with TestClient(second) as client:
                    self.assertEqual(client.get(f"/v1/plans/{plan}").status_code, 200)
                    self.assertEqual(client.post("/v1/chat/messages", json=query).json(), reply.json())
                    followup = client.post("/v1/chat/messages", json={
                        "message": "What deadlines do I have?", "client_message_id": str(uuid4()),
                        "conversation_id": conversation,
                    })
                    self.assertEqual(followup.json()["conversation_id"], conversation)
            finally:
                second.state.store.close()
