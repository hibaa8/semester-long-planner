from io import BytesIO
import unittest
from uuid import uuid4
from unittest.mock import patch

from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.constants import UserAccessPermissions
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from planner.api import create_app, identity
from planner.chat import ChatRouter
from planner.transcripts import TranscriptTimeout, parse_course_rows


def sample_pdf(*, password=None, allow_extract=True):
    doc = PdfWriter()
    page = doc.add_blank_page(width=600, height=700)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({
        NameObject("/F1"): font,
    })})
    stream = DecodedStreamObject()
    stream.set_data(
        b"BT /F1 18 Tf 50 640 Td (COMS W3134    Data Structures    3.0 A) Tj "
        b"0 -40 Td (MATH UN2015    Linear Algebra    3.0 IP) Tj ET"
    )
    page[NameObject("/Contents")] = stream
    if password is not None:
        permissions = UserAccessPermissions.all()
        if not allow_extract:
            permissions &= ~UserAccessPermissions.EXTRACT
        doc.encrypt(password, owner_password="test-owner", permissions_flag=permissions, algorithm="AES-256")
    buffer = BytesIO()
    doc.write(buffer)
    return buffer.getvalue()


class Profiles(unittest.TestCase):
    def setUp(self):
        self.app = create_app(router=ChatRouter(model=""))
        self.client = TestClient(self.app)
        self.owner = uuid4()
        self.app.dependency_overrides[identity] = lambda: self.owner

    def tearDown(self):
        self.app.state.store.close()

    def test_saved_profile_is_separate_from_schedule_and_chat_uses_it(self):
        profile = {
            "school": "columbia engineering", "major": "Computer Science", "term": "2027-spring",
            "graduation_term": "2029-spring", "year": 2, "max_credits": 16,
            "interests": ["AI"], "completed_course_codes": ["COMS W3134"],
        }
        response = self.client.put("/v1/profile", json=profile)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.app.state.store.for_owner("plans", self.owner), [])
        self.assertEqual(self.client.get("/v1/profile").json(), profile)
        response = self.client.post("/v1/chat/messages", json={
            "message": "Plan my schedule", "client_message_id": str(uuid4()),
        })
        self.assertEqual(response.json()["result"]["type"], "schedule_result")
        plan = self.app.state.store.for_owner("plans", self.owner)[0]
        self.assertEqual(plan.inputs.profile.min_credits, 12)
        self.assertEqual(plan.inputs.profile.major, "SEAS-CS-BS")
        self.assertEqual(plan.inputs.profile.completed_courses, ["COMS W3134"])
        self.owner = uuid4()
        self.assertIsNone(self.client.get("/v1/profile").json())

    def test_transcript_extracts_titles_and_flags_in_progress_without_saving(self):
        response = self.client.post("/v1/transcripts/extract", content=sample_pdf())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"method": "pdf_text", "courses": [
            {"code": "COMS W3134", "title": "Data Structures", "status": "completed"},
            {"code": "MATH UN2015", "title": "Linear Algebra", "status": "not_completed"},
        ]})
        self.assertIsNone(self.client.get("/v1/profile").json())
        self.assertEqual(self.client.get("/v1/traces").json(), [])
        self.assertEqual(self.client.post("/v1/transcripts/extract", content=b"not a transcript").status_code, 422)

    def test_common_transcript_course_code_formats(self):
        rows = parse_course_rows(
            "FALL 2026\nCOMSW3134 Data Structures 3 A\nCOMS3203W Discrete Math 4 A-\n"
            "MATH UN 2015 Linear Algebra IN PROGRESS\nAPMA 2000 Multivariable Calculus"
        )
        self.assertEqual({row.code: row.status for row in rows}, {
            "COMS W3134": "completed",
            "COMS W3203": "completed",
            "MATH UN2015": "not_completed",
            "APMA 2000": "review",
        })


    def test_pdf_permissions_distinguish_open_password_and_text_extraction(self):
        endpoint = "/v1/transcripts/extract"
        opened = self.client.post(endpoint, content=sample_pdf(password=""))
        self.assertEqual(opened.status_code, 200)
        self.assertEqual(opened.json()["courses"][0]["code"], "COMS W3134")
        locked = self.client.post(endpoint, content=sample_pdf(password="test-opening-password"))
        self.assertEqual(locked.status_code, 422)
        self.assertIn("opening password", locked.json()["detail"])
        restricted = self.client.post(endpoint, content=sample_pdf(password="", allow_extract=False))
        self.assertEqual(restricted.status_code, 422)
        self.assertIn("restricts text extraction", restricted.json()["detail"])

    def test_image_ocr_timeout_returns_an_actionable_error(self):
        with patch("planner.transcripts.ocr", side_effect=TranscriptTimeout("Reading the transcript timed out.")):
            response = self.client.post("/v1/transcripts/extract", content=b"\x89PNG\r\n\x1a\n")
        self.assertEqual(response.status_code, 504)
        self.assertIn("timed out", response.json()["detail"])
        self.assertEqual(self.client.get("/v1/profile").json(), None)
