import unittest
from uuid import uuid4

from fastapi.testclient import TestClient

from planner.api import create_app, identity
from planner.coursework import assess_workload, community_evidence, estimated_workload_fit, published_coursework, reported_weekly_hours
from planner.fixture import demo_snapshot
from planner.schema import Candidate, Citation, PlanInput, ProfileSettings, Review, ReviewContext
from planner.sources import program_rule
from planner.workflow import EvaluationAgent, PreferencesAgent, score_rubric


def profile(**fields):
    return ProfileSettings(school="SEAS", major="Computer Science", year=2, term="2027-spring",
                           graduation_term="2029-spring", max_credits=18, **fields)


class WorkloadPreferences(unittest.TestCase):
    def test_public_syllabus_is_tied_to_its_instructor_and_offering(self):
        section = demo_snapshot().sections[0].model_copy(update={"course_id": "COMS W4170", "instructor": "CHILTON, LYDIA"})
        label, details, citation = published_coursework(section)
        self.assertIn("Spring 2025", label)
        self.assertIn("weekly assignments", details)
        self.assertIn("columbia.edu", citation.url)
        self.assertIsNone(published_coursework(section.model_copy(update={"instructor": "Other Instructor"})))

    def test_parse_reported_range_from_matched_review_workload(self):
        review = Review(source=Citation(id="review", kind="review", title="Student review"), section_id="class",
                        summary="", workload="Usually 4–6 hrs/week for assignments.")
        self.assertEqual(reported_weekly_hours(review), (4, 6))
        self.assertIsNone(reported_weekly_hours(review.model_copy(update={"workload": "Up to 6 hours per week."})))
        self.assertIsNone(reported_weekly_hours(review.model_copy(update={"workload": "3 hours for each assignment."})))

    def test_course_levels_estimate_workload_without_displacing_a_requirement(self):
        snapshot = demo_snapshot()
        light = profile(preferred_workload="light").to_plan_input()
        sections = [
            snapshot.sections[index].model_copy(update={"course_id": code, "credits": 3})
            for index, code in enumerate(("COMS W3100", "COMS W4100", "COMS E6100"))
        ]
        candidates = [Candidate(id=section.course_id, sections=[section], credits=3) for section in sections]
        estimates = [estimated_workload_fit(candidate, [], "light")[0] for candidate in candidates]
        self.assertGreater(estimates[0], estimates[1])
        self.assertGreater(estimates[1], estimates[2])
        self.assertIsNone(assess_workload(candidates[0], [], "light")[0])
        evaluator = EvaluationAgent()
        source = Citation(id="review", kind="review", title="Matched workload")
        rated = ReviewContext(section_id=sections[2].id, reviews=[
            Review(source=source, section_id=sections[2].id, heavy=False, summary="Light workload.")
        ])
        score = evaluator.score(candidates[2], [rated], light, snapshot)
        self.assertEqual(score.components["workload_balance"], 1.0)
        self.assertFalse(any("Course numbers were used" in reason for reason in score.rationale))
        snapshot = snapshot.model_copy(update={
            "sections": sections,
            "requirements": [program_rule("core-advanced", "Required advanced course", ["COMS W4100"])],
        })
        contexts = {candidate.id: [ReviewContext(section_id=candidate.sections[0].id, reviews=[])]
                    for candidate in candidates[:2]}
        best, _ = evaluator.choose(candidates[:2], contexts, light, snapshot)
        self.assertEqual(best.candidate.id, "COMS W4100")
        self.assertTrue(any("Course numbers were used" in reason for reason in best.rationale))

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
