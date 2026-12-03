from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter
from uuid import UUID, uuid4

active_trace = ContextVar("active_trace", default=None)
active_span = ContextVar("active_span", default=None)


class RunTrace:
    def __init__(self, operation: str):
        self.run_id = str(uuid4())
        self.operation = operation
        self.started_at = datetime.now(timezone.utc).isoformat()
        self.started = perf_counter()
        self.steps = []
        self.owner: UUID | str | None = None

    def report(self, status: int) -> dict:
        return {
            "run_id": self.run_id,
            "operation": self.operation,
            "started_at": self.started_at,
            "duration_ms": round((perf_counter() - self.started) * 1000, 2),
            "http_status": status,
            "agent_summaries": [
                {"name": step["name"], "summary": step["metadata"].get("summary") or
                 f"Ran in {step['duration_ms']:g} ms with status {step['status']}. Expand the recorded steps for details."}
                for step in self.steps if step["kind"] in {"agent", "validator"}
            ],
            "steps": self.steps,
        }


@contextmanager
def span(kind: str, name: str, *, context: dict | None = None, **metadata):
    trace = active_trace.get()
    if trace is None:
        yield {}
        return
    step = {
        "id": len(trace.steps) + 1, "parent_id": active_span.get(),
        "kind": kind, "name": name, "metadata": metadata,
        "offset_ms": round((perf_counter() - trace.started) * 1000, 2),
    }
    if context is not None:
        step["context"] = context
    trace.steps.append(step)
    token = active_span.set(step["id"])
    started = perf_counter()
    try:
        yield metadata
        step["status"] = "ok"
    except BaseException as exc:
        step["status"] = "error"
        step["error_type"] = type(exc).__name__
        raise
    finally:
        step["duration_ms"] = round((perf_counter() - started) * 1000, 2)
        active_span.reset(token)


def trace_file(directory: str | Path, run_id: str | UUID) -> Path:
    return Path(directory).expanduser().resolve() / f"{UUID(str(run_id))}.json"


def write_trace(directory: str | Path, report: dict) -> Path:
    destination = trace_file(directory, report["run_id"])
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent, delete=False) as stream:
            temp = Path(stream.name)
            json.dump(report, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
        temp.replace(destination)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return destination
