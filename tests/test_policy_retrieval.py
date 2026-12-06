from datetime import date, datetime, timedelta, timezone
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient

from evaluations.policies import CASES, evaluate
from planner.api import create_app, identity
from planner.chat import ChatRouter, CourseAssistant, course_codes
from planner.fixture import demo_snapshot
from planner.policy_retrieval import policy_query, policy_response
from planner.schema import Candidate, Interval, ScheduleResult, ScoredCandidate


class PolicyRetrieval(unittest.TestCase):
    def test_policy_scenarios_through_chat(self):
        owner = [uuid4()]
        app = create_app(router=ChatRouter(model=""), db_path=":memory:", trace_dir=None)
        self.addCleanup(app.state.store.close)
        app.dependency_overrides[identity] = lambda: owner[0]
        with TestClient(app) as client:
            reports = evaluate(client, owner)
        self.assertEqual(len(reports), len(CASES))
        self.assertEqual([result for result in reports if not result["pass"]], [])
        self.assertFalse(app.state.store.for_owner("plans", owner[0]))

    def test_term_names_are_never_used_as_course_codes(self):
        self.assertEqual(course_codes("What changes in Spring 2027 for COMSW4170?"), ["COMS W4170"])

    def test_current_term_drop_uses_local_date_and_keeps_the_course_session_caveat(self):
        lookup = policy_query("Can I drop my GS course today?", today=date(2026, 12, 6))
        self.assertEqual(lookup.term, "2026-fall")
        answer = policy_response(lookup)
        self.assertIn("December 7, 2026", answer.message)
        self.assertIn("course session", answer.message)

    def test_schedule_workload_answer_uses_published_sources_without_student_reviews(self):
        snapshot = demo_snapshot()
        start = datetime(2027, 1, 20, 15, tzinfo=timezone.utc)
        section = snapshot.sections[0].model_copy(update={
            "course_id": "COMS W4170", "instructor": "CHILTON, LYDIA",
            "meetings": [Interval(start=start, end=start + timedelta(hours=2))],
        })
        schedule = ScheduleResult(plan_id=uuid4(), snapshot_id=snapshot.id, source_as_of=snapshot.as_of,
                                  demo=True, generated_count=1, validated_count=1, search_limited=False,
                                  recommended=ScoredCandidate(candidate=Candidate(id="x", sections=[section], credits=3),
                                                              instructor_context=[], citations=[], rationale=[],
                                                              score=.8, components={}, instructor_coverage=0))
        answer = CourseAssistant().answer(message="What is the workload of my schedule?", profile=None, plan=schedule, events=[])
        self.assertIn("2 scheduled class hours", answer.message)
        self.assertIn("Spring 2025 public syllabus", answer.message)
        self.assertIn("weekly assignments", answer.message)
        self.assertEqual([citation.id for citation in answer.citations], ["coursework:COMS W4170"])
