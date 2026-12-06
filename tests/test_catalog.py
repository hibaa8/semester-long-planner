import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from planner.api import create_app, identity
from planner.catalog import filter_rows, section_payload
from planner.chat import ChatRouter
from planner.directory import merge_directory
from planner.preference_evidence import matches_interest
from planner.sources import GLOBAL_CORE, SCIENCE_CORE, bulletin_sections, core_list_rules, meetings_for, prerequisites
from bs4 import BeautifulSoup


EXAMPLE = {
    "Course": "COMS3134W001", "CourseTitle": "Data Structures",
    "Term": "20271", "CallNumber": "12248", "NumFixedUnits": "030",
    "EnrollmentStatus": "O", "DepartmentCode": "COMS", "MaxSize": "160",
    "NumEnrolled": 0, "Instructor1Name": "EXAMPLE, PROFESSOR",
    "Meets1": "MW     09:00A-10:15A", "Meets3": "F      09:00A-10:15A",
}


class Catalog(unittest.TestCase):
    def setUp(self):
        self.app = create_app(router=ChatRouter(model=""))
        self.client = TestClient(self.app)
        self.owner = uuid4()
        self.app.dependency_overrides[identity] = lambda: self.owner

    def tearDown(self):
        self.app.state.store.close()

    def test_directory_keeps_zero_enrollment_leading_zero_and_meeting_slots(self):
        row = section_payload(dict(EXAMPLE, CallNumber="00007"))
        self.assertEqual(row[5], "00007")
        self.assertEqual(row[14], 0)
        self.assertEqual(row[16], 3)
        self.assertEqual(sorted(row[20]), ["1", "3"])
        self.assertEqual(filter_rows([EXAMPLE], "COMS W3134", 1, 0)[0], 1)

    def test_directory_can_use_verified_courses_outside_the_major_pages(self):
        row = dict(EXAMPLE, Course="PHIL3001UN001", DepartmentCode="PHIL", CourseTitle="Philosophy",
                   TypeCode="LC", DivisionCode="UN")
        url = "https://bulletin.columbia.edu/columbia-college/departments-instruction/philosophy/"
        with patch("planner.directory.bulletin_index", return_value={"PHIL UN3001": [url, 3, []]}):
            sections = merge_directory([], [row, dict(row, CallNumber="12345")], "2027-spring", meetings_for)
            self.assertEqual([(item.course_id, item.status, item.prerequisites) for item in sections],
                             [("PHIL UN3001", "open", [])] * 2)
            self.assertTrue(sections[0].meetings)
        with patch("planner.directory.bulletin_index", return_value={}):
            self.assertEqual(merge_directory([], [row], "2027-spring", meetings_for), [])

    def test_catalog_interest_survives_a_short_directory_title(self):
        url = "https://bulletin.columbia.edu/columbia-college/departments-instruction/history/"
        source = """<div class="courseblock">
          <div class="courseblocktitle">HIST UN2523. Health Inequality. 3 points.</div>
          <div class="courseblockdesc"><span>Contemporary inequality.</span></div>
          <p class="closed">Examines environmental justice and health policy. Includes weekly readings and a research paper.</p>
        </div>"""
        templates = {}
        list(bulletin_sections(source, url, "2027-spring", course_templates=templates, with_sections=False))
        catalog = templates["HIST UN2523"]
        row = dict(EXAMPLE, Course="HIST2523UN001", CourseTitle="HEALTH", DivisionCode="UN", TypeCode="LC")
        with patch("planner.directory.bulletin_index", return_value={
            catalog.course_id: [url, catalog.credits, catalog.prerequisites, catalog.title,
                                catalog.catalog_terms, catalog.catalog_expectations],
        }):
            section, = merge_directory([], [row], "2027-spring", meetings_for)
        self.assertEqual(section.title, "Health Inequality")
        self.assertEqual(matches_interest(section, "environmental justice"), 1)
        self.assertEqual(matches_interest(section, "robotics"), 0)
        self.assertEqual(section.catalog_expectations, ["weekly readings", "research paper"])

    def test_core_lists_are_scoped_to_the_requested_term_and_requirement(self):
        def table(code):
            return f'<table class="sc_courselist"><tr><td class="codecol">{code}</td></tr></table>'

        global_core = (f"<h2>Spring 2027</h2><p>Notes</p>{table('HIST UN2523')}"
                       f"<h2>Fall 2026</h2>{table('ANTH UN1008')}")
        approved, = core_list_rules(global_core, GLOBAL_CORE, "2027-spring")
        self.assertEqual((approved.count, approved.courses), (2, ["HIST UN2523"]))
        self.assertFalse(list(core_list_rules(global_core, GLOBAL_CORE, "2028-spring")))
        science = (f"<h2>Science B</h2>{table('CHEM UN1403')}"
                   f"<h2>Science C</h2>{table('PHYS UN1401')}")
        self.assertEqual([rule.courses for rule in core_list_rules(science, SCIENCE_CORE, "2027-spring")],
                         [["CHEM UN1403"], ["PHYS UN1401"]])

    def test_prerequisites_resolve_course_paths_without_granting_permission(self):
        def parse(text):
            block = BeautifulSoup(f'<div><span class="prereq">{text}</span></div>', "html.parser")
            return prerequisites(block, "COMS W4172")

        self.assertEqual(parse("Prerequisites: (COMS W4160) or (COMS W4170); Or instructor's permission"),
                         [["COMS W4160"], ["COMS W4170"]])
        self.assertEqual(parse("Prerequisites: (COMS W3134 or COMS W3137) and (COMS W3203)"),
                         [["COMS W3134", "COMS W3203"], ["COMS W3137", "COMS W3203"]])
        self.assertIsNone(parse("Prerequisites: COMS W4170 and permission of the instructor."))
        self.assertIsNone(parse("Prerequisites: COMS W4170 or COMS W4160 and COMS W3134."))

    def test_inline_prerequisites_are_not_treated_as_open_enrollment(self):
        def parse(code, text):
            block = BeautifulSoup(f'<div class="courseblockdesc">{text}</div>', "html.parser")
            return prerequisites(BeautifulSoup(f'<div>{block}</div>', "html.parser"), code)

        self.assertEqual(parse("STAT GU4221", "Prerequisites: STAT GU4205 or the equivalent. Time series analysis."),
                         [["STAT GU4205"]])
        self.assertIsNone(parse("POLS UN3921", "Prerequisites: the instructor’s permission. A senior seminar."))
        self.assertEqual(parse("PSYC BC2129", "Prerequisites: PSYC BC1001 Introduction to Psychology or "
                               "COGS UN1001 Introduction to Cognitive Science or permission of the instructor."),
                         [["PSYC BC1001"], ["COGS UN1001"]])

    def test_senior_mechanical_design_prerequisite_is_recognized_from_bulletin_markup(self):
        block = BeautifulSoup(
            '<div><span class="prereq">Prerequisites: (<a class="bubblelink">MECE E3420</a>) '
            'MECE E3420</span></div>', "html.parser",
        )
        self.assertEqual(prerequisites(block, "MECE E3430"), [["MECE E3420"]])

    def test_manual_course_query_reports_provenance_and_operator_gate(self):
        with patch("planner.api.directory_rows", new_callable=AsyncMock,
                   return_value=([EXAMPLE], "local_backup", datetime.now(timezone.utc))) as fetch:
            response = self.client.get("/v1/catalog/courses", params={
                "term": "2027-spring", "source": "backup", "q": "COMS W3134",
            })
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["source"], "local_backup")
            self.assertEqual(response.json()["sections"][0]["call_number"], "12248")
            self.assertEqual(fetch.await_args.kwargs["source"], "backup")
        with patch.dict("os.environ", {"PLANNER_CATALOG_REFRESH_TOKEN": "only-operator"}):
            response = self.client.post("/v1/catalog/courses/refresh?term=2027-spring")
        self.assertEqual(response.status_code, 403)


    def test_review_lookup_only_sends_published_course_instructor_pairs(self):
        with patch("planner.api.directory_rows", new_callable=AsyncMock,
                   return_value=([EXAMPLE], "postgres_snapshot", datetime.now(timezone.utc))), \
             patch("planner.api.fetch_reviews", new_callable=AsyncMock, return_value=([], [])) as reviews:
            denied = self.client.get("/v1/catalog/reviews", params={
                "course": "COMS W3134", "instructor": "Unlisted Person", "term": "2027-spring",
            })
            self.assertEqual(denied.status_code, 404)
            reviews.assert_not_awaited()
            allowed = self.client.get("/v1/catalog/reviews", params={
                "course": "COMS W3134", "instructor": "Professor Example", "term": "2027-spring",
            })
            self.assertEqual(allowed.status_code, 200)
            self.assertEqual(reviews.await_args.args[1][0].instructor, "EXAMPLE, PROFESSOR")
