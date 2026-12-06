"""Check major fit on synthetic profiles against the stored Columbia catalog.

Run from the repository root with `python -m evaluations.major_relevance`.
"""

import asyncio
import json
import os

from evaluations.columbia import CASES as COLUMBIA_CASES, TERM, profile_for
from evaluations.release_quality import CASES as RELEASE_CASES
from planner.catalog import CatalogDatabase
from planner.config import load_settings
from planner.programs import MECE_SEQUENCE, major_course_codes
from planner.schema import PlanInput, Profile, ScheduleResult
from planner.sources import LivePlanner
from planner.workflow import PlanningWorkflow, course_requirement_priorities, eligible_sections


def cases():
    yield from (profile_for(i, case) for i, case in enumerate(COLUMBIA_CASES))
    for _, major, year, cap, interests, history in RELEASE_CASES:
        yield PlanInput(term=TERM, profile=Profile(
            major=major, year=year, graduation_term=f"{2031 - year}-spring", min_credits=12, max_credits=cap,
            interests=interests, completed_courses=[code.replace(":", " ") for code in history.split()],
        ))
    yield PlanInput(term=TERM, profile=Profile(
        major="SEAS-MECE-BS", year=4, graduation_term=TERM, min_credits=12, max_credits=18,
        interests=["mechanical design"], completed_courses=[
            *(code for term in MECE_SEQUENCE[:-1] for code in term),
            "APMA E2101", "CHEM UN1403", "PHYS UN1401", "PHYS UN1402", "COMS W1004", "ENGL CC1010",
        ],
    ))
    yield PlanInput(term=TERM, profile=Profile(
        major="SEAS-EEE-BS", year=3, graduation_term="2028-spring", min_credits=12, max_credits=18,
        interests=["water"], completed_courses=[
            "MATH UN1101", "MATH UN1102", "ENGI E1006", "APMA E2000", "APMA E2101", "EESC UN2100",
            "EAEE E2100", "CHEM UN1403", "PHYS UN1401", "PHYS UN1402", "ENGL CC1010",
        ],
    ))
    for index in (5, 12, 18):
        case = profile_for(index, COLUMBIA_CASES[index])
        for school in ("CC", "GS") if case.profile.major == "SEAS-CS-BS" else ("GS",):
            profile = case.profile.model_copy(update={"major": f"{school}-{case.profile.major.split('-')[1]}-BA"})
            yield case.model_copy(update={"profile": profile})


def evaluate(workflow, request, snapshot):
    result = workflow.run(request, snapshot)
    report = {"major": request.profile.major, "year": request.profile.year, "interests": request.profile.interests}
    if not isinstance(result, ScheduleResult):
        return {**report, "blocked": result.codes}
    candidate = result.recommended.candidate
    completed = set(request.profile.completed_courses)
    courses = {section.course_id for section in candidate.sections if section.credits}
    in_major = major_course_codes(snapshot.major, snapshot.sections, snapshot.requirements)
    eligible = {section.course_id for section in eligible_sections(snapshot.sections, request) if section.credits}
    credited = course_requirement_priorities(snapshot.requirements, completed, courses)
    progress = {course for course, priority in credited.items() if priority >= 3}
    senior_cs = snapshot.major.endswith(("-CS-BS", "-CS-BA")) and request.profile.year == 4
    minimum_major = 3 if senior_cs or snapshot.major in {"SEAS-MECE-BS", "SEAS-EEE-BS"} else 1
    failures = []
    related = (courses & in_major) | progress
    if len(related) < min(minimum_major, len(eligible & in_major)):
        failures.append("insufficient_major_fit")
    if snapshot.major == "SEAS-MECE-BS" and request.profile.year == 4 and "MECE E3430" not in courses:
        failures.append("senior_design_missing")
    return {**report, "credits": candidate.credits, "courses": sorted(courses), "major_courses": sorted(courses & in_major),
            "major_progress": sorted(progress), "eligible_major_count": len(eligible & in_major),
            "fit_failures": failures, "validation_errors": workflow.validator.errors(candidate, request, snapshot)}


async def main():
    load_settings()
    catalog = CatalogDatabase(os.environ["PLANNER_CATALOG_DATABASE_URL"])
    rows, observed_at = await asyncio.to_thread(catalog.latest_rows, TERM)
    if not rows:
        raise RuntimeError(f"No stored catalog for {TERM}")

    async def stored(term):
        return (rows, observed_at) if term == TERM else ([], None)

    workflow = PlanningWorkflow()
    planner = LivePlanner(workflow, [], stored=stored)
    requests = list(cases())
    by_major = {request.profile.major: request for request in requests}
    snapshots = dict(zip(by_major, await asyncio.gather(*(planner.load_snapshot(r) for r in by_major.values()))))
    print(json.dumps({"stored_rows": len(rows), "term": TERM, "programs": sorted(snapshots)}), flush=True)
    reports = [evaluate(workflow, request, snapshots[request.profile.major]) for request in requests]
    for report in reports:
        print(json.dumps(report), flush=True)
    if any(report.get("blocked") or report.get("validation_errors") or report.get("fit_failures") for report in reports):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
