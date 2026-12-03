from unittest import TestCase
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from planner.api import create_app, identity
from planner.chat import ChatRouter
from planner.comparison import BlindJudgment, OneShotChoice
from test_planner import request


class ComparisonTests(TestCase):
    def setUp(self):
        self.app = create_app(router=ChatRouter(model="test-model"))
        self.owner = uuid4()
        self.app.dependency_overrides[identity] = lambda: self.owner
        self.client = TestClient(self.app)

    def test_baseline_is_opt_in_and_judge_receives_blind_schedules(self):
        body = request().model_dump(mode="json")
        body["profile"]["goals"] = ["Software systems"]
        marks = {item: {"score": 9, "reason": "Test evidence"}
                 for item in ("calendar", "workload", "degree_fit", "preferences")}
        result = BlindJudgment.model_validate({"a": marks, "b": marks})
        proposal = OneShotChoice(section_ids=["unknown-section"], rationale="Private baseline reasoning")
        with patch("planner.comparison._run", new_callable=AsyncMock, side_effect=[proposal, result]) as run:
            primary = self.client.post("/v1/plans", json=body).json()
            route = f"/v1/plans/{primary['plan_id']}"
            self.assertEqual(self.client.post(route + "/evaluate").status_code, 409)
            run.assert_not_awaited()
            response = self.client.post(route + "/one-shot")
            self.assertEqual(response.status_code, 200)
            self.assertIn("UNKNOWN_OR_DUPLICATE_SECTION", response.json()["validation_errors"])
            self.assertEqual(self.client.post(route + "/one-shot").json(), response.json())
            with patch("planner.comparison.randbelow", return_value=1):
                evaluation = self.client.post(route + "/evaluate")
            self.assertEqual(evaluation.status_code, 200)
            data = evaluation.json()
            self.assertEqual(data["winner"], "primary")
            self.assertEqual(data["primary"]["label"], "B")
            self.assertLessEqual(data["one_shot"]["score"], 4)
            self.assertEqual(run.await_count, 2)
            judge = run.await_args.args[-1]
            self.assertEqual(set(judge["schedules"]), {"A", "B"})
            self.assertEqual(judge["profile"]["goals"], ["Software systems"])
            for schedule in judge["schedules"].values():
                self.assertEqual(set(schedule), {"sections", "credits", "validation_errors", "instructor_evidence"})
        self.owner = uuid4()
        self.assertEqual(self.client.post(route + "/evaluate").status_code, 404)

    def test_followups_use_conversation_schedule_and_explicit_term(self):
        app = create_app(router=ChatRouter(model=""))
        app.dependency_overrides[identity] = lambda: self.owner
        client = TestClient(app)

        def chat(message, **fields):
            return client.post("/v1/chat/messages", json={
                "message": message, "client_message_id": str(uuid4()), **fields,
            }).json()

        plan = chat("Plan my schedule", plan_input=request().model_dump(mode="json"))
        self.assertEqual(plan["result"]["type"], "schedule_result")
        conversation = {"conversation_id": plan["conversation_id"]}
        self.assertIn("Tuesday", chat("What classes do I have on Tuesday?", **conversation)["result"]["message"])
        self.assertIn("Subject:", chat("Write an email to my professor about office hours.", **conversation)["result"]["message"])
        self.assertEqual(client.put("/v1/profile", json={
            "major": "CS", "school": "SEAS", "term": "2027-spring",
            "graduation_term": "2028-spring", "year": 3, "max_credits": 12,
        }).status_code, 200)
        different = chat("Plan my schedule for fall 2027.", **conversation)
        self.assertEqual(different["result"]["type"], "blocked")
        self.assertIn("SNAPSHOT_UNAVAILABLE", different["result"]["codes"])
