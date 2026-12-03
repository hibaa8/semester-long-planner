import unittest

from fastapi.testclient import TestClient

from planner.api import create_app, identity
from planner.coursework import assess_coursework, coursework_formats
from planner.fixture import demo_snapshot
from planner.schema import Candidate, Citation, ProfileSettings, Review, ReviewContext
from planner.workflow import PreferencesAgent, score_rubric


def profile(**fields):
    return ProfileSettings(school="SEAS", major="Computer Science", year=2, term="2027-spring",
                           graduation_term="2029-spring", max_credits=18, **fields)


class CourseworkPreferences(unittest.TestCase):
    def test_saved_preferences_reach_shortlist(self):
        from uuid import uuid4

        snapshot = demo_snapshot()
        first, second = snapshot.sections[0], snapshot.sections[-1]
        snapshot = snapshot.model_copy(update={
            "requirements": [],
            "sections": [first, second.model_copy(update={"description": "A final project is required."})],
        })
        app = create_app(snapshot=snapshot)
        owner = uuid4()
        app.dependency_overrides[identity] = lambda: owner
        with TestClient(app) as client:
            body = profile(preferred_workflow="projects", preferred_workload="light").model_dump(mode="json")
            response = client.put("/v1/profile", json=body)
            self.assertEqual(response.status_code, 200)
            saved = ProfileSettings.model_validate(client.get("/v1/profile").json())
        self.assertEqual(saved.preferred_workload, "light")
        ordered = PreferencesAgent().order(saved.to_plan_input(), snapshot)
        self.assertEqual(ordered[0][0].id, second.id)
        self.assertAlmostEqual(sum(score_rubric(saved.to_plan_input().profile).values()), 1)

    def test_workload_scores_only_when_the_available_evidence_settles_the_preference(self):
        sections = [s for i, s in enumerate(demo_snapshot().sections) if i in (0, 2, 4, 5)]
        sections = [s.model_copy(update={"description": "A final project is required."}) for s in sections]
        candidate = Candidate(id="evidence", sections=sections, credits=12)
        settings = profile(preferred_workflow="projects", preferred_workload="light").to_plan_input().profile
        citation = Citation(id="sample", kind="review", title="Sample matched review")
        def contexts(flags):
            return [ReviewContext(section_id=s.id, reviews=[Review(source=citation, section_id=s.id,
                                                                    heavy=flag, summary="")])
                    for s, flag in zip(sections, flags)]

        workflow, workload, notes, _ = assess_coursework(candidate, contexts([False, False, False]), settings)
        self.assertEqual(workflow, 1.0)
        self.assertEqual(workload, 1.0)
        self.assertIn("3/4", notes[1])
        _, workload, _, _ = assess_coursework(candidate, contexts([True]), settings)
        self.assertIsNone(workload)
        _, workload, _, _ = assess_coursework(candidate, contexts([True, True, False, False]), settings)
        self.assertAlmostEqual(workload, 2 / 3)

    def test_forum_is_context_and_optional_work_does_not_count(self):
        section = demo_snapshot().sections[0].model_copy(
            update={"course_id": "COMS W3157", "description": "The final project is optional."}
        )
        candidate = Candidate(id="forum", sections=[section], credits=section.credits)
        settings = profile(preferred_workflow="labs").to_plan_input().profile
        workflow, _, notes, sources = assess_coursework(candidate, [], settings)
        self.assertIsNone(workflow)
        self.assertIn("anecdotal", notes[-1])
        self.assertTrue(sources[0].url.startswith("https://www.reddit.com/"))
        self.assertEqual(coursework_formats(section.description), frozenset())
