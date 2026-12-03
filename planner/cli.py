import argparse
import json
import os
from pathlib import Path
import sys
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from .chat import ChatRouter
from .config import DEFAULT_DB, DEFAULT_TRACE_DIR, load_settings
from .fixture import demo_snapshot
from .schema import PlanInput
from .tracing import trace_file, write_trace


LOCAL_USER = UUID("962f13cf-7673-400f-ab54-412d2eeecadf")


def demo_input():
    snapshot = demo_snapshot()
    return {
        "term": snapshot.term,
        "profile": {
            "major": snapshot.major,
            "year": 3,
            "completed_courses": [],
            "graduation_term": "2028-spring",
            "min_credits": 12,
            "max_credits": 12,
            "interests": ["systems"],
        },
    }


def print_trace(trace):
    print(f"\nTrace {trace['run_id']} · HTTP {trace['http_status']} · {trace['duration_ms']:g} ms")
    depths = {}
    for event in trace["steps"]:
        depth = depths.get(event["parent_id"], -1) + 1
        depths[event["id"]] = depth
        indent = "  " * (depth + 1)
        print(f"{indent}{event['kind']}: {event['name']} · {event['duration_ms']:g} ms · {event['status']}")
        details = dict(event["metadata"])
        if "error_type" in event:
            details["error_type"] = event["error_type"]
        if details:
            print(f"{indent}  {json.dumps(details, ensure_ascii=False)}")


def show(payload, trace, as_json, path=None):
    if as_json:
        print(json.dumps({"response": payload, "trace": trace, "trace_file": str(path) if path else None}, indent=2, ensure_ascii=False))
        return
    result = payload.get("result", payload)
    if result.get("type") == "schedule_result":
        item = result["recommended"]
        candidate = item["candidate"]
        label = "Demo schedule" if result["demo"] else "Schedule"
        print(f"{label} · {candidate['credits']:g} credits · score {item['score']:.3f}")
        for section in candidate["sections"]:
            print(f"  {section['id']}  {section['title']}")
            for meeting in section["meetings"] or []:
                print(f"    {meeting['start']} to {meeting['end']}")
        for line in item["rationale"]:
            print(f"  {line}")
    else:
        print(result.get("message", result.get("detail", result)))
        if result.get("suggested_change"):
            print(result["suggested_change"])
    for warning in result.get("warnings", []):
        print(f"  Note: {warning}")
    for citation in result.get("citations", result.get("recommended", {}).get("citations", [])):
        print(f"  Source: {citation['title']} ({citation['url'] or citation['id']})")
    if "conversation_id" in payload:
        print(f"Conversation: {payload['conversation_id']}")
    if trace:
        print_trace(trace)
        if path:
            print(f"Trace file: {path}")


def main():
    parser = argparse.ArgumentParser(description="Run local semester planner queries and inspect their traces.")
    parser.add_argument("query", nargs="?", help="Question. Omit to start an interactive session.")
    parser.add_argument("--conversation", type=UUID, help="Resume a previously printed conversation ID.")
    parser.add_argument("--plan-input", type=Path, help="Read a structured profile for live catalog planning without OpenAI intake.")
    parser.add_argument("--demo-plan", action="store_true", help="Run the complete planner against a demo profile.")
    parser.add_argument("--offline", action="store_true", help="Use local chat routing without OpenAI.")
    parser.add_argument("--json", action="store_true", help="Output the full response and trace as JSON.")
    parser.add_argument("--show-run", type=UUID, help="Read a saved trace by run ID.")
    parser.add_argument("--db", type=Path, help="Override the local SQLite path.")
    args = parser.parse_args()

    load_settings()
    db_path = args.db or os.getenv("PLANNER_DB_PATH", DEFAULT_DB)
    if args.db:
        os.environ["PLANNER_DB_PATH"] = str(db_path)
    trace_dir = os.getenv("PLANNER_TRACE_DIR", DEFAULT_TRACE_DIR)
    if args.show_run:
        from .storage import SQLiteStore
        store = SQLiteStore(db_path)
        try:
            trace = store.get("traces", LOCAL_USER, args.show_run) or store.get("traces", "local", args.show_run)
        finally:
            store.close()
        if trace is None:
            print("Run not found in this SQLite database.", file=sys.stderr)
            return 1
        path = write_trace(trace_dir, trace)
        if args.json:
            print(json.dumps(trace, indent=2, ensure_ascii=False))
        else:
            print_trace(trace)
            print(f"Trace file: {path}")
        return 0

    if args.demo_plan and args.plan_input:
        parser.error("--demo-plan and --plan-input are mutually exclusive.")
    try:
        plan_input = PlanInput.model_validate_json(args.plan_input.read_text()).model_dump(mode="json") if args.plan_input else None
    except (OSError, ValueError):
        parser.error("--plan-input must point to a readable file matching the PlanInput schema.")
    if not (args.offline or args.demo_plan or plan_input or os.getenv("OPENAI_API_KEY")):
        parser.error("Set OPENAI_API_KEY (or OPENAI_KEY) in .env, or use --offline.")
    if args.json and not (args.query or args.demo_plan or plan_input):
        parser.error("--json requires one query, --plan-input, or --demo-plan.")

    from .api import app, create_app, identity
    if args.offline or args.demo_plan:
        api = create_app(router=ChatRouter(model=""), db_path=db_path, trace_dir=trace_dir,
                         snapshot=demo_snapshot() if args.demo_plan else None, live=not args.demo_plan)
    else:
        api = app
    api.dependency_overrides[identity] = lambda: LOCAL_USER
    conversation = str(args.conversation) if args.conversation else None
    try:
        with TestClient(api) as client:
            while True:
                try:
                    query = args.query or ("Build a demo schedule" if args.demo_plan else
                                           "Build a schedule from the supplied profile" if plan_input else input("You: ").strip())
                except (EOFError, KeyboardInterrupt):
                    print()
                    return 0
                if query.casefold() in {"/exit", "/quit"}:
                    return 0
                if not query:
                    continue
                body = {"message": query, "client_message_id": str(uuid4()), "conversation_id": conversation}
                if args.demo_plan:
                    body["plan_input"] = demo_input()
                elif plan_input is not None:
                    body["plan_input"] = plan_input
                response = client.post("/v1/chat/messages", json=body)
                payload = response.json()
                run_id = response.headers.get("X-Planner-Run-ID")
                trace = api.state.store.get("traces", LOCAL_USER, run_id) if run_id else None
                path = trace_file(trace_dir, run_id) if run_id else None
                show(payload, trace, args.json, path if path and path.is_file() else None)
                conversation = payload.get("conversation_id", conversation)
                if args.query or args.demo_plan or plan_input:
                    return 0 if response.is_success else 1
    finally:
        api.dependency_overrides.clear()
        api.state.store.close()


if __name__ == "__main__":
    raise SystemExit(main())
