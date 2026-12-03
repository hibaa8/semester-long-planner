import unittest

from planner.comparison import judge_payload
from planner.fixture import demo_snapshot
from planner.programs import COLLEGE_PROGRAMS, college_rules, needs_college_seminar_permission
from planner.schema import Candidate, ProfileSettings
from planner.sources import course_code


class CollegePrograms(unittest.TestCase):
    def test_political_science_has_current_introductions_and_major_specific_evidence(self):
        profile = ProfileSettings(
            school="Columbia College", major="Political Science", term="2027-spring",
            graduation_term="2029-spring", year=2, max_credits=20,
        ).to_plan_input()
        self.assertEqual(profile.profile.max_credits, 18)
        rules = college_rules(profile.profile.major, [])
        self.assertIn("POLS UN2000", rules[0].courses)
        self.assertNotIn("POLS UN1201", rules[0].courses)
        self.assertEqual(rules[2].count, 2)
        snapshot = demo_snapshot().model_copy(update={"major": profile.profile.major, "requirements": rules})
        candidate = Candidate(id="test", sections=[], credits=0)
        payload = judge_payload([(candidate, []), (candidate, [])], profile, snapshot, [])
        self.assertEqual(payload["common_sources"]["columbia_sequence"], COLLEGE_PROGRAMS["CC-POLS-BA"])
        self.assertIn("end of junior year", payload["recommended_sequence"])

    def test_psychology_statistics_and_missing_provider_course_code(self):
        rules = college_rules("CC-PSYC-BA", [])
        self.assertIn("PSYC UN1660", rules[1].courses)
        self.assertIn("PSYC UN1490", rules[2].courses)
        self.assertIsNone(course_code(None))


    def test_seminar_permission_is_distinct_from_general_open_status(self):
        self.assertTrue(needs_college_seminar_permission("POLS UN3961"))
        self.assertTrue(needs_college_seminar_permission("PSYC UN3620"))
        self.assertTrue(needs_college_seminar_permission("PSYC GU4244"))
        self.assertFalse(needs_college_seminar_permission("PSYC UN2235"))
        self.assertFalse(needs_college_seminar_permission("POLS UN3220"))
