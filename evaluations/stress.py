"""Stress-test local guest state using synthetic profiles and no model calls."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Lock
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from planner.api import GUEST_COOKIE, create_app

ORIGIN = "https://planner.test"
with patch.dict("os.environ", {"PLANNER_CATALOG_DATABASE_URL": ""}):
    app = create_app(guest_mode=True)
counts = Counter()
lock = Lock()


def request(client, method, path, expected=200, **kwargs):
    response = client.request(method, path, **kwargs)
    assert response.status_code == expected, (method, path, response.status_code, response.text[:250])
    with lock:
        counts[method] += 1
    return response.json()


def selection(candidate, revision):
    return {"candidate_id": candidate, "expected_revision": revision, "idempotency_key": str(uuid4())}


def student(index):
    with TestClient(app, base_url=ORIGIN) as client:
        request(client, "GET", "/v1/session/config")
        assert request(client, "GET", "/v1/profile") is None
        assert request(client, "GET", "/v1/plans/selected") is None
        profile = {
            "school": "SEAS", "major": "Computer Science", "year": 2, "term": "2027-spring",
            "graduation_term": "2029-spring", "max_credits": 18, "interests": [f"Synthetic student {index}"],
            "preferred_workload": ("balanced", "light", "challenging")[index % 3],
        }
        request(client, "PUT", "/v1/profile", json=profile)
        answer = request(client, "POST", "/v1/chat/messages", json={
            "message": "Plan my schedule", "client_message_id": str(uuid4()),
        })
        plan = answer["result"]
        assert plan["type"] == "schedule_result", plan
        route = f"/v1/plans/{plan['plan_id']}"
        endpoint = f"{route}/selection"
        original = selection(plan["recommended"]["candidate"]["id"], 0)
        first = request(client, "POST", endpoint, json=original)
        assert first == request(client, "POST", endpoint, json=original)
        restored = request(client, "GET", "/v1/plans/selected")
        assert restored["selected_candidate_id"] == original["candidate_id"]
        assert request(client, "GET", "/v1/profile")["interests"] == profile["interests"]
        revision = restored["revision"]
        alternative = plan["alternatives"][0]["candidate"]["id"]
        active_cookie = client.cookies[GUEST_COOKIE]

        def change(candidate):
            with TestClient(app, base_url=ORIGIN, headers={"Cookie": f"{GUEST_COOKIE}={active_cookie}"}) as worker:
                response = worker.post(endpoint, json=selection(candidate, revision))
                with lock:
                    counts["POST"] += 1
                return response.status_code

        with ThreadPoolExecutor(max_workers=2) as race:
            statuses = list(race.map(change, (original["candidate_id"], alternative)))
        assert sorted(statuses) == [200, 409], statuses
        assert request(client, "GET", "/v1/plans/selected")["revision"] == revision + 1
        future = datetime.now(timezone.utc) + timedelta(days=2)
        event = {
            "kind": "deadline", "title": f"Test deadline {index}", "details": "",
            "idempotency_key": str(uuid4()), "plan_id": plan["plan_id"],
            "when": {"start": future.isoformat(), "end": (future + timedelta(minutes=40)).isoformat()},
        }
        saved_event = request(client, "POST", "/v1/semester/events", json=event)
        assert saved_event == request(client, "POST", "/v1/semester/events", json=event)
        upcoming = request(client, "POST", "/v1/chat/messages", json={
            "message": "What are my upcoming deadlines?", "client_message_id": str(uuid4()),
        })
        assert event["title"] in upcoming["result"]["message"]
        with TestClient(app, base_url=ORIGIN) as stranger:
            request(stranger, "GET", "/v1/session/config")
            request(stranger, "GET", route, expected=404)
            assert request(stranger, "GET", "/v1/profile") is None


if __name__ == "__main__":
    start = perf_counter()
    with ThreadPoolExecutor(max_workers=8) as workers:
        list(workers.map(student, range(30)))
    count = sum(counts.values())
    print(f"30 isolated guest flows, 30 competing edit pairs, {count} HTTP requests in {perf_counter() - start:.2f} seconds.")
    print("Verified guest isolation, selection and semester event replay, and saved-state recall.")
