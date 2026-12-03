import unittest
from uuid import uuid4

from fastapi.testclient import TestClient

from planner.api import create_app, identity
from planner.coursework import assess_workload, community_evidence
from planner.fixture import demo_snapshot
from planner.schema import Candidate, Citation, PlanInput, ProfileSettings, Review, ReviewContext
from planner.workflow import PreferencesAgent, score_rubric


def profile(**fields):
    return ProfileSettings(school="SEAS", major="Computer Science", year=2, term="2027-spring",
                           graduation_term="2029-spring", max_credits=18, **fields)


class WorkloadPreferences(unittest.TestCase):
    def test_saved_workload_is_used_and_legacy_workflow_is_ignored(self):
        snapshot = demo_snapshot()
        app = create_app(snapshot=snapshot)
        owner = uuid4()
        app.dependency_overrides[identity] = lambda: owner
        with TestClient(app) as client:
            body = profile(preferred_workload="light").model_dump(mode="json")
            response = client.put("/v1/profile", json={**body, "preferred_workflow": "projects"})
            self.assertEqual(response.status_code, 200)
            saved_body = client.get("/v1/profile").json()
        self.assertNotIn("preferred_workflow", saved_body)
        saved = ProfileSettings.model_validate(saved_body)
        inputs = saved.to_plan_input()
        previous_run = inputs.model_dump(mode="json")
        previous_run["profile"]["preferred_workflow"] = "projects"
        legacy_inputs = PlanInput.model_validate(previous_run)
        self.assertEqual(inputs.profile.preferred_workload, "light")
        self.assertEqual(
            PreferencesAgent().order(legacy_inputs, snapshot), PreferencesAgent().order(inputs, snapshot),
        )
        rubric = score_rubric(legacy_inputs.profile)
        self.assertNotIn("coursework_fit", rubric)
        self.assertEqual(rubric["workload_balance"], .15)
        self.assertAlmostEqual(sum(rubric.values()), 1)

    def test_workload_scores_only_when_the_available_evidence_settles_the_preference(self):
        sections = [s for i, s in enumerate(demo_snapshot().sections) if i in (0, 2, 4, 5)]
        candidate = Candidate(id="evidence", sections=sections, credits=12)
        citation = Citation(id="sample", kind="review", title="Sample matched review")

        def contexts(flags):
            return [ReviewContext(section_id=s.id, reviews=[Review(source=citation, section_id=s.id,
                                                                    heavy=flag, summary="")])
                    for s, flag in zip(sections, flags)]

        workload, notes = assess_workload(candidate, contexts([False, False, False]), "light")
        self.assertEqual(workload, 1.0)
        self.assertIn("3/4", notes[0])
        workload, _ = assess_workload(candidate, contexts([True]), "light")
        self.assertIsNone(workload)
        workload, _ = assess_workload(candidate, contexts([True, True, False, False]), "light")
        self.assertAlmostEqual(workload, 2 / 3)

    def test_forum_reports_are_available_as_context(self):
        section = demo_snapshot().sections[0].model_copy(update={"course_id": "COMS W3157"})
        notes = community_evidence([section])
        self.assertEqual(notes[0]["kind"], "anecdote")
        self.assertTrue(notes[0]["url"].startswith("https://www.reddit.com/"))
        candidate = Candidate(id="forum", sections=[section], credits=section.credits)
        workload, _ = assess_workload(candidate, [], "light")
        self.assertIsNone(workload)
