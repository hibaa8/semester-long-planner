from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient

from planner.api import create_app, identity
from planner.chat import ChatRouter
from planner.fixture import demo_snapshot
from planner.storage import SQLiteStore


class ScheduleCuration(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.database = Path(workspace.name) / "draft.sqlite3"
        snapshot = demo_snapshot()
        sections = {section.id: section for section in snapshot.sections}
        sections["DEMO-CS5-A"].prerequisites = [["COMS W3134"]]
        sections["DEMO-CS3-A"].course_id = "COMS E5999"
        lab = sections["DEMO-CS1-B"].model_copy(update={
            "id": "DEMO-CS1-LAB", "credits": 0, "meetings": sections["DEMO-CS4-A"].meetings,
        })
        sections["DEMO-CS1-A"].linked_section_ids = [lab.id]
        snapshot.sections.append(lab)
        econ = sections["DEMO-CS2-A"].model_copy(update={
            "id": "econ-intro-a", "course_id": "ECON UN1105", "title": "Principles of Economics",
        })
        snapshot.sections.extend([
            econ,
            econ.model_copy(update={"id": "econ-intro-b"}),
            econ.model_copy(update={"id": "econ-eligible", "course_id": "ECON UN2257", "title": "Economic Data"}),
            econ.model_copy(update={"id": "econ-prereq", "course_id": "ECON GU4000",
                                    "prerequisites": [["ECON UN3211"]]}),
            econ.model_copy(update={"id": "econ-closed", "course_id": "ECON GU4800", "status": "closed"}),
            econ.model_copy(update={"id": "other-department", "course_id": "IEOR E4444",
                                    "title": "Applied Economics for Engineers"}),
        ])
        self.app = create_app(snapshot=snapshot, db_path=self.database, router=ChatRouter(model=""))
        self.addCleanup(self.app.state.store.close)
        self.owner = uuid4()
        self.app.dependency_overrides[identity] = lambda: self.owner
        self.client = TestClient(self.app)
        self.profile = {"school": "SEAS", "major": "Computer Science", "year": 2,
                        "term": "2027-spring", "graduation_term": "2029-spring", "max_credits": 18,
                        "completed_course_codes": []}
        self.path = "/v1/schedule-draft"

    def change(self, revision, section, action="add"):
        return self.client.put(self.path, json={
            "term": "2027-spring", "expected_revision": revision, "section_id": section, "action": action,
        })

    def review(self, revision):
        return self.client.post(self.path + "/review", json={"term": "2027-spring", "expected_revision": revision})

    def test_search_add_reload_and_select_individual_sections(self):
        self.assertIsNone(self.client.get(self.path).json())
        self.assertEqual(self.client.put("/v1/profile", json=self.profile).status_code, 200)
        self.assertEqual(self.client.get(self.path).json(), {"term": "2027-spring", "revision": 0, "sections": []})
        search = self.client.get(self.path + "/options", params={"q": "data structures"}).json()
        self.assertEqual((search["term"], search["revision"]), ("2027-spring", 0))
        self.assertEqual({row["sections"][0]["id"] for row in search["options"]}, {"DEMO-CS1-A", "DEMO-CS1-B"})
        added = self.change(0, "DEMO-CS1-A")
        self.assertEqual(added.status_code, 200, added.text)
        self.assertEqual({s["id"] for s in added.json()["sections"]}, {"DEMO-CS1-A", "DEMO-CS1-LAB"})
        self.assertEqual(self.review(1).status_code, 409)
        self.assertEqual(self.change(1, "DEMO-CS4-A").status_code, 409)
        self.assertEqual(self.change(1, "DEMO-CS5-A").status_code, 409)
        self.assertEqual(self.change(1, "COMS E5999").status_code, 404)
        self.assertEqual(self.change(0, "DEMO-CS1-A", "remove").status_code, 409)
        removed = self.change(1, "DEMO-CS1-A", "remove")
        self.assertEqual(removed.json()["sections"], [])

        for revision, section in enumerate(("DEMO-CS1-B", "DEMO-CS2-A", "DEMO-CS4-A", "DEMO-MATH-A"), 2):
            added = self.change(revision, section)
            self.assertEqual(added.status_code, 200, added.text)
        reopened = SQLiteStore(self.database)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.get("schedule_drafts", self.owner, "2027-spring").revision, 6)
        self.assertIsNone(self.client.get("/v1/plans/selected").json())
        reviewed = self.review(6)
        self.assertEqual(reviewed.status_code, 200, reviewed.text)
        plan = reviewed.json()
        candidate = plan["recommended"]["candidate"]
        self.assertEqual(candidate["credits"], 12)
        self.assertIsNone(self.client.get("/v1/plans/selected").json())
        selected = self.client.post(f"/v1/plans/{plan['plan_id']}/selection", json={
            "candidate_id": candidate["id"], "expected_revision": 0, "idempotency_key": str(uuid4()),
        })
        self.assertEqual(selected.status_code, 200, selected.text)
        self.assertEqual(self.client.get("/v1/plans/selected").json()["plan"]["plan_id"], plan["plan_id"])
        question = self.client.post("/v1/chat/messages", json={
            "message": "What requirements does my saved schedule cover?", "client_message_id": str(uuid4()),
        }).json()
        answer = self.client.post("/v1/chat/messages", json={
            "conversation_id": question["conversation_id"], "client_message_id": str(uuid4()),
            "message": "Which of those classes is likely the most demanding, and what evidence do you have?",
        }).json()["result"]
        self.assertIn("doesn’t support a full workload ranking", answer["message"])
        self.assertIn("scheduled class hours", answer["message"])

        self.owner = uuid4()
        self.assertEqual(self.client.put("/v1/profile", json=self.profile).status_code, 200)
        self.assertEqual(self.client.get(self.path).json()["sections"], [])
        self.assertEqual(self.change(0, "DEMO-CS1-B", "remove").status_code, 404)
        self.assertIsNone(self.client.get("/v1/plans/selected").json())

    def test_economics_course_discovery_with_and_without_a_saved_schedule(self):
        self.profile["max_credits"] = 12
        self.assertEqual(self.client.put("/v1/profile", json=self.profile).status_code, 200)

        def ask(message):
            response = self.client.post("/v1/chat/messages", json={
                "message": message, "client_message_id": str(uuid4()),
            })
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()["result"]

        def codes(result):
            return [item["sections"][0]["course_id"] for item in result["course_suggestions"]]

        question = "what are some courses in econ i can take"
        browse = ask(question)
        self.assertCountEqual(codes(browse), ["ECON UN1105", "ECON UN2257"])
        self.assertIn("saved course history", browse["message"])
        self.assertFalse(browse["can_propose_addition"])
        self.assertIsNone(self.client.get("/v1/plans/selected").json())
        self.assertEqual(self.client.get(self.path).json()["sections"], [])
        self.assertCountEqual(codes(ask("Which economics classes can I take in Spring 2027?")), codes(browse))
        self.assertIn("requested term", ask("What courses in econ can I take in Fall 2027?")["message"])

        for revision, section in enumerate(("DEMO-CS1-B", "DEMO-CS2-A", "DEMO-CS4-A", "DEMO-MATH-A")):
            added = self.change(revision, section)
            self.assertEqual(added.status_code, 200, added.text)
        plan = self.review(4).json()
        selected = self.client.post(f"/v1/plans/{plan['plan_id']}/selection", json={
            "candidate_id": plan["recommended"]["candidate"]["id"], "expected_revision": 0,
            "idempotency_key": str(uuid4()),
        })
        self.assertEqual(selected.status_code, 200, selected.text)

        browse = ask(question)
        self.assertCountEqual(codes(browse), ["ECON UN1105", "ECON UN2257"])
        self.assertIn("require a change", browse["message"])
        self.assertFalse(browse["can_propose_addition"])
        self.assertEqual(codes(ask("Which econ classes can I add?")), [])
        self.assertEqual(self.client.get("/v1/plans/selected").json()["plan"]["plan_id"], plan["plan_id"])

    def test_completed_history_changes_eligibility(self):
        self.profile["completed_course_codes"] = ["COMS W3134"]
        self.assertEqual(self.client.put("/v1/profile", json=self.profile).status_code, 200)
        graduate = self.change(0, "DEMO-CS3-A")
        self.assertEqual(graduate.status_code, 409, graduate.text)
        self.assertIn("eligibility", graduate.json()["detail"])
        result = self.change(0, "DEMO-CS5-A")
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["sections"][0]["id"], "DEMO-CS5-A")
