"""Compare the release planner with GPT-6 Sol on synthetic Columbia students."""

import asyncio
import json

from planner.comparison import generate_one_shot, judge_schedules
from planner.config import load_settings
from planner.schema import PlanInput, Profile, ScheduleResult
from planner.sources import LivePlanner
from planner.workflow import PlanningWorkflow

CASES = (
    ("SEAS CS sophomore", "SEAS-CS-BS", 2, 17, ["systems", "music"],
     "COMS:W1004 MATH:UN1101 MATH:UN1102 ENGI:E1102 ENGL:CC1010 CHEM:UN1403 PHYS:UN1401"),
    ("SEAS MECE junior", "SEAS-MECE-BS", 3, 19, ["manufacturing", "music"],
     "MATH:UN1101 MATH:UN1102 APMA:E2000 APMA:E2101 ENME:E3105 MECE:E3018 MECE:E3100 MECE:E3301 "
     "MECE:E3408 MECE:E3414 ENGI:E1102 ENGL:CC1010 COMS:W1004 PHYS:UN1401 PHYS:UN1402 CHEM:UN1403"),
    ("CC Psychology junior", "CC-PSYC-BA", 3, 17, ["cognition", "philosophy"],
     "PSYC:UN1001 PSYC:UN1610 HUMA:CC1001 HUMA:CC1002 COCI:CC1101 ENGL:CC1010 SCNC:CC1000"),
    ("CC Political Science sophomore", "CC-POLS-BA", 2, 17, ["international relations"],
     "POLS:UN1601 POLS:UN2601 HUMA:CC1001 HUMA:CC1002 ENGL:CC1010 SCNC:CC1000"),
)
TERM = "2027-spring"
MODEL = "gpt-6-sol"


def courses(candidate):
    return [section.course_id for section in candidate.sections if section.credits]


async def compare(case):
    name, major, year, cap, interests, history = case
    inputs = PlanInput(term=TERM, profile=Profile(
        major=major, year=year, graduation_term="2028-spring" if year == 3 else "2029-spring",
        completed_courses=[code.replace(":", " ") for code in history.split()], min_credits=12, max_credits=cap, interests=interests,
    ))
    workflow = PlanningWorkflow()
    plan, snapshot = await LivePlanner(workflow, []).plan(inputs)
    if not isinstance(plan, ScheduleResult):
        return {"profile": name, "blocked": plan.codes}
    primary = plan.recommended.candidate
    baseline = await generate_one_shot(MODEL, inputs, snapshot, workflow)
    verdicts = await asyncio.gather(*(
        judge_schedules(MODEL, primary, baseline, inputs, snapshot, workflow, snapshot.reviews, primary_first=first)
        for first in (True, False)
    ))
    return {
        "profile": name, "snapshot": snapshot.id,
        "planner_courses": courses(primary), "one_shot_courses": courses(baseline.candidate),
        "planner_flags": workflow.validator.errors(primary, inputs, snapshot),
        "one_shot_flags": baseline.validation_errors,
        "judge_orders": [{"winner": result.winner, "planner": result.primary.score, "one_shot": result.one_shot.score}
                         for result in verdicts],
    }


async def main():
    load_settings()
    results = await asyncio.gather(*(compare(case) for case in CASES), return_exceptions=True)
    for case, result in zip(CASES, results):
        if isinstance(result, BaseException):
            result = {"profile": case[0], "error": type(result).__name__}
        print(json.dumps(result), flush=True)
    if any(isinstance(result, BaseException) or not result.get("judge_orders") or result["planner_flags"]
           for result in results):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
