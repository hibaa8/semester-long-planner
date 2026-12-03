import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from planner.api import create_app, identity
from planner.catalog import filter_rows, section_payload
from planner.chat import ChatRouter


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
