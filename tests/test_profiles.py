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
from planner.fixture import demo_snapshot
from planner.schema import Citation, Requirement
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

    def test_cs_sophomore_can_supply_course_history_in_chat(self):
        fixture = demo_snapshot()
        codes = ["COMS W1004", "COMS W3157", "COMS W3203", "COMS W3261",
                 "ECON GU4630", "IEOR E4012", "MATH UN2015", "IEOR E4511"]
        sections = [section.model_copy(update={"course_id": code}) for section, code in zip(fixture.sections, codes)]
        from planner.sources import meetings_for
        for section, day in zip(sections, ("M", "T", "W", "Th", "F", "Sa", "Su", "M")):
            start, end = ("10:10am", "11:25am") if section.course_id == "IEOR E4511" else ("8:40am", "9:55am")
            section.meetings = meetings_for([f"{day} {start} - {end}"], fixture.term)
        sections[1].prerequisites = [["COMS W3134"]]
        sections[2].prerequisites = [["COMS W1004"]]
        sections[3].status = "closed"
        snapshot = fixture.model_copy(update={"demo": False, "sections": sections, "requirements": [
            Requirement(source=Citation(id=f"seas-cs-core-{index}", kind="requirement", title=code), courses=[code], count=1)
            for index, code in enumerate(codes[:4], 1)
        ]})
        app = create_app(snapshot=snapshot, router=ChatRouter(model=""))
        self.addCleanup(app.state.store.close)
        app.dependency_overrides[identity] = lambda: self.owner
        client = TestClient(app)
        profile = {"school": "SEAS", "major": "CS", "year": 2, "term": "2027-spring",
                   "graduation_term": "2029-spring", "max_credits": 18}
        self.assertEqual(client.put("/v1/profile", json=profile).status_code, 200)

        def chat(message, conversation_id=None):
            response = client.post("/v1/chat/messages", json={
                "message": message, "conversation_id": conversation_id, "client_message_id": str(uuid4()),
            })
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        for reply, expected in (("COMS W1004, COMS W3134", {"COMS W3157", "COMS W3203"}),
                                ("none", {"COMS W1004"})):
            initial = chat("Plan my schedule")
            self.assertEqual(initial["result"]["type"], "needs_input")
            self.assertEqual(initial["result"]["fields"], ["completed_courses"])
            result = chat(reply, initial["conversation_id"])["result"]
            self.assertEqual(result["type"], "schedule_result")
            picked = {section["course_id"] for section in result["recommended"]["candidate"]["sections"]}
            self.assertEqual(picked.intersection(codes[:4]), expected)
        self.assertEqual(len(app.state.store.for_owner("plans", self.owner)), 2)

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
