import unittest
from unittest.mock import AsyncMock, patch

import httpx

from planner.course_load import recommendation_counts
from planner.fixture import demo_snapshot
from planner.major_registry import MAJORS, mentioned_major, resolve_major
from planner.programs import applied_mathematics_rules, major_course_codes
from planner.schema import ProfileSettings
from planner.sources import fetch_snapshot


class MajorCoverage(unittest.IsolatedAsyncioTestCase):
    def test_major_aliases_are_school_specific(self):
        cases = [
            ("SEAS", "Math", "SEAS-APMA-BS"),
            ("C's", "Applied Mathematics (B.S.)", "SEAS-APMA-BS"),
            ("Columbia College", "Math", "CC-MATHEMATICS-BA"),
            ("General Studies", "Mathematics", "GS-MATHEMATICS-BA"),
            ("General Studies", "Computer Science–Mathematics", "GS-COMPUTER-SCIENCE-MATHEMATICS-BA"),
            ("CC", "Film Studies", "CC-FILM-STUDIES-BA"),
            ("Columbia Engineering", "BME", "SEAS-BIOMEDICAL-ENGINEERING-BS"),
            ("CC", "Electrical Engineering", None),
            ("SEAS", "CC-MATHEMATICS-BA", None),
            ("SEAS", "Business", None),
        ]
        for school, major, expected in cases:
            with self.subTest(school=school, major=major):
                self.assertEqual(resolve_major(school, major), expected)

        self.assertEqual(mentioned_major("SEAS, math, year 2"), "SEAS-APMA-BS")
        self.assertEqual(mentioned_major("I'm studying computer science-mathematics at GS."),
                         "GS-COMPUTER-SCIENCE-MATHEMATICS-BA")
        self.assertEqual(mentioned_major("I major in math at SEAS and like mechanical engineering."),
                         "SEAS-APMA-BS")

    def test_catalog_names_round_trip_through_profile(self):
        for code, major in MAJORS.items():
            with self.subTest(major=code):
                school = code.split("-", 1)[0]
                profile = ProfileSettings(school=school, major=major.name, year=2, max_credits=21,
                                          term="2027-spring", graduation_term="2029-spring").to_plan_input().profile
                self.assertEqual(profile.major, code)
                self.assertEqual(profile.max_credits, 21 if school == "SEAS" else 18)
                self.assertEqual(recommendation_counts(profile), (5,) if school == "SEAS" else (5, 4))

    def test_applied_mathematics_named_rules_use_published_choices(self):
        rules = applied_mathematics_rules()
        self.assertIn(["APMA E3101", "MATH UN2010", "COMS W3561"], [rule.courses for rule in rules])
        self.assertIn(["MATH UN2030"], [rule.courses for rule in rules])
        self.assertNotIn("APMA E2101", {course for rule in rules for course in rule.courses})
        self.assertTrue(all(rule.source.url == MAJORS["SEAS-APMA-BS"].url for rule in rules))

    async def test_new_major_catalog_uses_the_right_school_core(self):
        section = demo_snapshot().sections[0].model_copy(update={"course_id": "SOCI UN1000"})

        def bulletin(request):
            return httpx.Response(200, text="<html></html>")

        async with httpx.AsyncClient(transport=httpx.MockTransport(bulletin)) as client:
            for major in ("SEAS-APMA-BS", "CC-SOCIOLOGY-BA", "GS-SOCIOLOGY-BA"):
                school = major.split("-", 1)[0].lower()
                with self.subTest(major=major), patch(
                    "planner.sources.directory_rows", new_callable=AsyncMock, return_value=([{}], "bulletin", None)
                ), patch("planner.sources.merge_directory", return_value=[section]):
                    snapshot = await fetch_snapshot(client, "2027-spring", major, [])
                self.assertEqual(snapshot.major, major)
                core = {rule.source.id for rule in snapshot.requirements if "-core-" in rule.source.id}
                self.assertTrue(core)
                self.assertTrue(all(id_.startswith(f"{school}-core-") for id_ in core))
                if school == "seas":
                    self.assertIn("APMA E3101", {course for rule in snapshot.requirements for course in rule.courses})
                else:
                    self.assertEqual(major_course_codes(major, snapshot.sections, snapshot.requirements), {"SOCI UN1000"})
                    self.assertTrue(any("Check which courses count toward your major" in warning for warning in snapshot.warnings))
