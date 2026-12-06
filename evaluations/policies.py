"""Evaluate policy answers through the chat API with a fixed set of scenarios."""

from dataclasses import dataclass
import json
from tempfile import TemporaryDirectory
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from planner.api import create_app, identity
from planner.chat import ChatRouter


@dataclass(frozen=True)
class Case:
    name: str
    questions: tuple[str, ...]
    contains: tuple[str, ...]
    source: str | None = None
    avoids: tuple[str, ...] = ()
    school: str | None = None


CASES = (
    Case("cc-core-drop-spring", ("When is the Columbia College deadline to drop a Core course in Spring 2027?",),
         ("January 29, 2027", "Core course"), "/columbia-college/academic-calendar/", ("February 23, 2027",)),
    Case("cc-drop-versus-withdraw", ("What’s the deadline to drop or withdraw at CC in Spring 2027?",),
         ("February 23, 2027", "April 26, 2027", "with a W"), "/columbia-college/academic-calendar/"),
    Case("gs-late-drop", ("Will I get a W if I drop a class in General Studies?",),
         ("late drop deadline", "GPA-neutral W", "course session"), "/general-studies/academic-policies/dropping-courses/"),
    Case("gs-fall-withdrawal-date", ("When is the last day to withdraw from a GS course in Fall 2026?",),
         ("October 13, 2026", "December 7, 2026", "with a W"), "www.gs.columbia.edu/content/academic-calendar"),
    Case("seas-major-approval", ("Can I drop a major course now if I’m in SEAS?",),
         ("advising dean", "department approval", "course session"), "/academic-procedures-standards/"),
    Case("whole-term-withdrawal", ("How do I withdraw from the entire semester as a GS student?",),
         ("entire term", "GS adviser"), "/leaves-absence-withdrawals/", ("GPA-neutral W",)),
    Case("cc-core-pass-fail", ("Can I take a Core course pass/fail at Columbia College?",),
         ("Core are ineligible",), "/columbia-college/regulations/"),
    Case("cc-pass-fail-date", ("When is the Pass/D/Fail deadline in Spring 2027?",),
         ("May 3, 2027", "eligible"), "/columbia-college/academic-calendar/", school="CC"),
    Case("gs-pass-fail-limit", ("How many classes can I take P/D/F per term at GS?",),
         ("one course per term",), "/general-studies/academic-policies/grades/"),
    Case("seas-pass-fail-credit", ("Does a pass/fail course count toward my Engineering degree? I’m in SEAS.",),
         ("two eligible nontechnical electives", "3000 level"), "/academic-procedures-standards/"),
    Case("compare-pass-fail", ("Compare P/D/F in CC and GS.",),
         ("Core are ineligible", "one course per term"), "/general-studies/academic-policies/grades/"),
    Case("cc-distribution-overlap", ("Can a Columbia College Science Core class count for both the Core and a major?",),
         ("Science or Language", "shared Core courses"), "/requirements-degree-bachelor-arts/"),
    Case("two-majors-overlap", ("How does double counting work for two majors in Columbia College?",),
         ("up to two additional courses", "approved for both"), "/requirements-degree-bachelor-arts/"),
    Case("no-wrong-school-overlap", ("Can I double-count GS courses for the Core and a major?",),
         ("couldn’t verify a school-specific rule",), avoids=("An eligible Global Core",)),
    Case("cross-registration-host", ("Whose deadlines apply when I cross-register?",),
         ("Host-school registration deadlines",), "/content/cross-registration"),
    Case("business-school", ("Can I cross-register at Columbia Business School?",),
         ("Business School controls", "available to cross-registrants"), "/enrollment-waitlists"),
    Case("teachers-college", ("How do I take a course at Teachers College?",),
         ("written instructor approval", "Vergil request"), "/content/cross-registration"),
    Case("gs-core-petition", ("When is the GS Core petition window for Spring 2027?",),
         ("January 19 to January 21, 2027",), "/the-core/core-registration-and-petitions/"),
    Case("missing-school", ("Will I get a W if I withdraw from a class?",),
         ("Which school are you in", "course session"), "/content/add-or-drop-class"),
    Case("unknown-term", ("When is the drop deadline in Spring 2029 for Columbia College?",),
         ("don’t have a verified policy for that term",), "/content/academic-calendar", ("February 23, 2027",)),
    Case("school-follow-up", ("How does pass/fail work in CC?", "What about General Studies?"),
         ("one course per term",), "/general-studies/academic-policies/grades/", ("Core are ineligible",)),
    Case("term-follow-up", ("What’s the drop deadline for CC?", "Spring 2027"),
         ("February 23, 2027",), "/columbia-college/academic-calendar/"),
    Case("core-follow-up", ("What’s the drop deadline for CC in Spring 2027?", "What if it’s a Core course?"),
         ("January 29, 2027",), "/columbia-college/academic-calendar/", ("February 23, 2027",)),
    Case("existing-registration-shortcut", ("When does Fall 2027 registration end?",),
         ("April 16, 2027", "September 17, 2027"), "/content/academic-calendar"),
)


def evaluate(client, owner):
    reports = []
    for case in CASES:
        owner[0] = uuid4()
        if case.school:
            saved = client.put("/v1/profile", json={"school": case.school, "major": "Computer Science",
                "term": "2027-spring", "graduation_term": "2028-spring", "year": 3, "max_credits": 18})
            saved.raise_for_status()
        conversation = None
        for question in case.questions:
            r = client.post("/v1/chat/messages", json={"message": question, "client_message_id": str(uuid4()),
                                                        "conversation_id": conversation})
            r.raise_for_status()
            data = r.json()
            conversation = data["conversation_id"]
        result = data["result"]
        body = result.get("message", "").casefold()
        misses = [fragment for fragment in case.contains if fragment.casefold() not in body]
        forbidden = [fragment for fragment in case.avoids if fragment.casefold() in body]
        has_source = case.source is None or any(case.source in (s.get("url") or "") for s in result.get("citations", []))
        reports.append({"case": case.name, "pass": not misses and not forbidden and has_source,
                        "missing": misses, "forbidden": forbidden, "expected_source_found": has_source})
    return reports


def main():
    owner = [uuid4()]
    with TemporaryDirectory() as directory:
        app = create_app(router=ChatRouter(model=""), db_path=Path(directory) / "policies.sqlite3", trace_dir=None)
        app.dependency_overrides[identity] = lambda: owner[0]
        with TestClient(app) as client:
            results = evaluate(client, owner)
        app.state.store.close()
    print(json.dumps({"passed": sum(row["pass"] for row in results), "total": len(results), "cases": results}, indent=2))


if __name__ == "__main__":
    main()
