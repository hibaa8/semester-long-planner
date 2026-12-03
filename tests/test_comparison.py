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
            reference = self.client.get("/v1/comparison/reference").json()
            self.assertIn("| Case | Program |", reference["benchmark"])
            self.assertEqual(self.client.post(route + "/evaluate").status_code, 409)
            run.assert_not_awaited()
            response = self.client.post(route + "/one-shot")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(run.await_args.args[2], reference["prompt"])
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


    def test_revision_revalidates_alternatives_without_a_new_search(self):
        with patch.dict("os.environ", {"OPENAI_API_KEY": ""}):
            app = create_app(router=ChatRouter(model=""))
        app.dependency_overrides[identity] = lambda: self.owner
        client = TestClient(app)
        body = request().model_dump(mode="json")
        body["profile"]["max_credits"] = 18
        initial = client.post("/v1/chat/messages", json={
            "message": "Plan my schedule", "plan_input": body, "client_message_id": str(uuid4()),
        }).json()
        self.assertEqual(len(initial["result"]["recommended"]["candidate"]["sections"]), 5)
        self.assertTrue(initial["result"]["alternatives"][0]["ranking_reason"])
        self.assertEqual(len(initial["result"]["alternatives"]) + len(initial["result"]["rejected"]) + 1,
                         initial["result"]["generated_count"])
        for prompt, count in (("I want 4 classes", 4), ("I was doing 4 classes but I want 5 classes", 5)):
            response = client.post("/v1/chat/messages", json={
                "message": prompt, "client_message_id": str(uuid4()), "conversation_id": initial["conversation_id"],
            })
            result = response.json()["result"]
            self.assertIn("Revalidated existing alternatives", result["revision_note"])
            self.assertEqual(len(result["recommended"]["candidate"]["sections"]), count)
            trace = client.get("/v1/traces/" + response.headers["X-Planner-Run-ID"]).json()
            names = [item["name"] for item in trace["agent_summaries"]]
            self.assertIn("Validator · review existing candidates", names)
            self.assertIn("Evaluation Agent", names)
            self.assertNotIn("Scheduling Agent", names)

    def test_revision_regenerates_if_no_stored_candidate_matches(self):
        app = create_app(router=ChatRouter(model=""))
        app.dependency_overrides[identity] = lambda: self.owner
        client = TestClient(app)
        body = request().model_dump(mode="json")
        body["profile"].update(max_credits=18, course_count=4)
        initial = client.post("/v1/chat/messages", json={
            "message": "Plan my schedule", "plan_input": body, "client_message_id": str(uuid4()),
        }).json()
        response = client.post("/v1/chat/messages", json={
            "message": "I want more classes", "client_message_id": str(uuid4()),
            "conversation_id": initial["conversation_id"],
        })
        proposal = response.json()["result"]
        self.assertIn("built and verified new schedules", proposal["revision_note"])
        self.assertEqual(len(proposal["recommended"]["candidate"]["sections"]), 5)
