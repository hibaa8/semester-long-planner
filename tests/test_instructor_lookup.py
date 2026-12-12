import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from planner.api import create_app, identity
from planner.chat import ChatRouter, instructor_lookup
from planner.fixture import demo_snapshot


class InstructorLookup(unittest.TestCase):
    def setUp(self):
        snapshot = demo_snapshot().model_copy(update={"demo": False})
        self.app = create_app(snapshot=snapshot, router=ChatRouter(model=""))
        student = uuid4()
        self.app.dependency_overrides[identity] = lambda: student
        self.client = self.enterContext(TestClient(self.app))
        self.ai = {"course_id": 26, "course_code": "COMS W4701", "course_name": "Artificial Intelligence"}
        self.ml = {"course_id": 1921, "course_code": "COMS W4771", "course_name": "Machine Learning"}
        self.person = {"professor_id": 13639, "first_name": "Tony", "last_name": "Dear"}
        self.directory = [
            {"Term": "20271", "Course": "COMS4701WV01", "CallNumber": "17699",
             "Instructor1Name": "DEAR, TONY B", "CourseTitle": "Artificial Intelligence"},
            {"Term": "20271", "Course": "COMS4701W001", "CallNumber": "12372",
             "Instructor1Name": "ANOTHER, PROFESSOR", "CourseTitle": "Artificial Intelligence"},
        ]

    def send(self, message, conversation_id=None):
        reply = self.client.post("/v1/chat/messages", json={
            "message": message, "client_message_id": str(uuid4()), "conversation_id": conversation_id,
        })
        self.assertEqual(reply.status_code, 200, reply.text)
        return reply.json()

    def ask(self, message):
        return self.send(message)["result"]

    def review(self, id_, course, person):
        return {"review_id": id_, "course_header": course, "professor_header": person,
                "content": "The problem sets were useful.", "workload": "Problem sets and two exams."}

    async def culpa(self, client, url, params=None):
        def respond(data):
            return httpx.Response(200, json=data, request=httpx.Request("GET", url))

        if url.endswith("/professor/search"):
            self.assertEqual(params["queryString"], "tony dear")
            return respond([{"professor_header": self.person}])
        if url.endswith("/course/search"):
            self.assertIn(params["queryString"], {"COMS W4701", "Artificial Intelligence"})
            return respond([{"course_header": self.ai}, {"course_header": self.ml}])
        if url.endswith("/review/course/26"):
            self.assertEqual(params["professor_filter"], 13639)
            return respond({"reviews": [
                self.review(100, self.ai, self.person),
                self.review(200, self.ai, {**self.person, "professor_id": 999}),
                self.review(300, self.ml, self.person),
            ]})
        if url.endswith("/review/professor/13639"):
            return respond({"reviews": [self.review(300, self.ml, self.person)]})
        self.fail(f"Unexpected evidence request for {url}")

    def test_named_course_matches_title_alias_and_filters_both_review_keys(self):
        with patch("planner.api.directory_rows", new=AsyncMock(return_value=(self.directory, "stored", None))), patch(
            "planner.sources.public_evidence_get", side_effect=self.culpa
        ):
            result = self.ask("what are the reviews like for AI with tony dear")
        self.assertIn("COMS W4701", result["message"])
        self.assertIn("Tony B Dear is listed for Spring 2027", result["message"])
        self.assertIn("Across 1 matched review", result["message"])
        self.assertNotIn("Machine Learning", result["message"])
        self.assertEqual({item["id"] for item in result["citations"]}, {"directory:2027-spring:17699", "culpa-review:100"})

    def test_course_list_distinguishes_current_listings_from_historical_reviews(self):
        with patch("planner.api.directory_rows", new=AsyncMock(return_value=(self.directory, "stored", None))), patch(
            "planner.sources.public_evidence_get", side_effect=self.culpa
        ):
            result = self.ask("Which courses does Tony Dear teach in Spring 2027?")
        current, history = result["message"].split("\n\n")
        self.assertIn("Spring 2027", current)
        self.assertIn("COMS W4701", current)
        self.assertNotIn("COMS W4771", current)
        self.assertIn("COMS W4771", history)

    def test_historical_pair_reviews_do_not_claim_a_current_assignment(self):
        history_only = [{**self.directory[0], "Course": "COMS3203W001"}]
        with patch("planner.api.directory_rows", new=AsyncMock(return_value=(history_only, "stored", None))), patch(
            "planner.api.public_evidence_get", side_effect=httpx.ConnectError("Bulletin unavailable")
        ), patch("planner.sources.public_evidence_get", side_effect=self.culpa):
            result = self.ask("Reviews for Artificial Intelligence with Tony Dear")
        self.assertIn("couldn’t verify that Tony B Dear is listed", result["message"])
        self.assertIn("COMS W4701", result["message"])
        self.assertEqual([item["id"] for item in result["citations"]], ["culpa-review:100"])

    def test_unknown_people_are_not_sent_to_culpa(self):
        with patch("planner.api.directory_rows", new=AsyncMock(return_value=(self.directory, "stored", None))), patch(
            "planner.sources.public_evidence_get", new_callable=AsyncMock
        ) as public:
            result = self.ask("What courses does Unknown Person teach?")
        public.assert_not_awaited()
        self.assertIn("couldn’t verify a published Columbia listing", result["message"])

    def test_explicit_term_and_professor_label_are_parsed(self):
        self.assertEqual(
            instructor_lookup("How are the reviews for Artificial Intelligence taught by Prof. Tony Dear in Spring 2027?"),
            ("Tony Dear", "Artificial Intelligence", False),
        )

    def test_review_followup_reuses_the_previous_instructor_in_the_same_chat(self):
        rows = AsyncMock(return_value=(self.directory, "stored", None))
        with patch("planner.api.directory_rows", new=rows), patch(
            "planner.sources.public_evidence_get", side_effect=self.culpa
        ):
            start = self.send("What courses does Tony Dear teach in Spring 2027?")
            chat_id = start["conversation_id"]
            followup = "what are his reviews like for ARTIFICIAL INTELLIGENCE"
            result = self.send(followup, chat_id)["result"]
            self.assertIn("Tony B Dear is listed for Spring 2027 in COMS W4701", result["message"])
            self.assertIn("culpa-review:100", {item["id"] for item in result["citations"]})
            self.assertNotIn("culpa-review:100", {item["id"] for item in self.ask(followup)["citations"]})

            named = self.ask("What are Tony Dear’s AI reviews like?")
            self.assertIn("culpa-review:100", {item["id"] for item in named["citations"]})

    def test_followup_recovers_an_instructor_from_a_legacy_chat(self):
        with patch("planner.api.directory_rows", new=AsyncMock(return_value=(self.directory, "stored", None))), patch(
            "planner.sources.public_evidence_get", side_effect=self.culpa
        ):
            chat_id = self.send("What courses does Tony Dear teach?")["conversation_id"]
            from uuid import UUID
            from planner.schema import ChatInput, ChatResult, Message
            # Existing production chats can already contain the failed follow-up.
            user = self.app.dependency_overrides[identity]()
            followup = "what are his reviews like for ARTIFICIAL INTELLIGENCE"
            id_ = uuid4()
            self.app.state.store.put("messages", user, id_, (
                ChatInput(message=followup, client_message_id=id_, conversation_id=UUID(chat_id)),
                ChatResult(message_id=id_, conversation_id=UUID(chat_id),
                           result=Message(message="Which course should I look up?")),
            ))
            state = self.app.state.store.get("conversations", user, UUID(chat_id))
            state.review_instructor = state.review_term = None
            self.app.state.store.put("conversations", user, UUID(chat_id), state)
            result = self.send("what are his reviews like for ARTIFICIAL INTELLIGENCE", chat_id)["result"]
            self.assertIn("culpa-review:100", {item["id"] for item in result["citations"]})
