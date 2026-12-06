"""Run the Columbia planner vs. One Shot, using the hosted catalog and a blind judge.

From the repository root: PYTHONPATH=. .venv/bin/python evaluations/columbia.py
"""
import argparse
import asyncio
from datetime import datetime, time, timezone
from hashlib import sha256
import json
import os
from pathlib import Path

from openai import APIConnectionError, APITimeoutError, RateLimitError
from zoneinfo import ZoneInfo

import httpx

from planner.catalog import CatalogDatabase
from planner.comparison import (ONE_SHOT_PROMPT, ONE_SHOT_VERSION, OneShotResult, community_evidence, generate_one_shot,
                                judge_schedules, public_section)
from planner.config import DEFAULT_MODEL, load_settings
from planner.registration import POLICY_RECORDS
from planner.schema import Blocked, Candidate, Interval, PlanInput, Profile, TermSnapshot
from planner.sources import REVIEW_PAIR_LIMIT, fetch_reviews, fetch_snapshot, plan_review_sections
from planner.tracing import active_trace, RunTrace, write_trace
from planner.workflow import SCORING_VERSION, PlanningWorkflow
from evaluations.advisor_review import advisor_review
from evaluations.elective_profiles import elective_profiles

TERM = "2027-spring"
PROGRAMS = ("SEAS-CS-BS", "CC-PSYC-BA", "CC-POLS-BA")
# Synthetic course histories are cumulative by academic year. These are planning
# profiles, not real transcripts or claims that named students took these courses.
COMMON_CC = ["HUMA CC1001", "ENGL CC1010", "HUMA CC1002", "COCI CC1101", "COCI CC1102"]
COMPLETED = {
    PROGRAMS[0]: [
        ["COMS W1004", "MATH UN1101", "ENGL CC1010"],
        ["COMS W3134", "ENGI E1006", "MATH UN1102"],
        ["COMS W3157", "COMS W3203", "MATH UN2015", "APMA E2000"],
        ["COMS W3261", "CSEE W3827", "COMS W4701"],
    ],
    PROGRAMS[1]: [
        COMMON_CC[:2],
        COMMON_CC[2:] + ["PSYC UN1001"],
        ["PSYC UN1610", "PSYC UN2235", "PSYC UN2630", "PSYC UN2450"],
        ["PSYC UN1420", "PSYC UN2210"],
    ],
    PROGRAMS[2]: [
        COMMON_CC[:2],
        COMMON_CC[2:] + ["POLS UN2201", "STAT UN1101"],
        ["POLS UN2501", "POLS UN3706", "POLS UN3615"],
        ["POLS UN3250", "POLS UN3660"],
    ],
}
CASES = [
    (0, 1, "discrete mathematics", 16), (0, 2, "AI", 18), (0, 2, "design", 17),
    (0, 3, "machine learning", 18), (0, 3, "systems", 16), (0, 4, "algorithms", 18),
    (0, 4, "visualization", 17),
    (1, 1, "psychology", 15), (1, 1, "statistics", 17), (1, 2, "cognition", 16),
    (1, 2, "social psychology", 18), (1, 3, "neuroscience", 17), (1, 3, "research methods", 16),
    (1, 4, "developmental psychology", 18),
    (2, 1, "american politics", 16), (2, 1, "comparative politics", 18),
    (2, 2, "international politics", 17), (2, 2, "political theory", 16),
    (2, 3, "research methods", 18), (2, 4, "international relations", 17),
]


def profile_for(index, spec):
    group, year, interest, cap = spec
    major = PROGRAMS[group]
    # Distinct known calendar blocks, in New York time, during the semester.
    start = datetime(2027, 2, 1 + index % 5, 10 + index % 5, tzinfo=ZoneInfo("America/New_York"))
    busy = Interval(start=start, end=start.replace(minute=45))
    completed = [course for year_courses in COMPLETED[major][:year] for course in year_courses]
    return PlanInput(term=TERM, busy_blocks=[busy], profile=Profile(
        major=major, year=year, interests=[interest], completed_courses=completed,
        graduation_term=f"{2031 - year}-spring", min_credits=12, max_credits=cap,
        # Alternate synthetic load preferences independently of the schedules produced.
        course_count=4 + index % 2,
        earliest_start=time(9) if index % 7 == 3 else None,
    ))


async def benchmark(output, *, electives=False, review_model=None):
    load_settings()
    baseline_model = os.getenv("PLANNER_ONE_SHOT_MODEL", "gpt-6-sol")
    judge_model = os.getenv("PLANNER_EVALUATION_MODEL") or os.getenv("PLANNER_OPENAI_MODEL") or DEFAULT_MODEL
    catalog = CatalogDatabase(os.environ["PLANNER_CATALOG_DATABASE_URL"])
    rows, date = await asyncio.to_thread(catalog.latest_rows, TERM)
    if not rows:
        raise RuntimeError("A hosted Spring 2027 catalog is required.")
    print(f"Supabase {TERM}: {len(rows):,} Directory sections", flush=True)
    profiles = list(elective_profiles(TERM)) if electives else [profile_for(i, case) for i, case in enumerate(CASES)]
    programs = tuple(dict.fromkeys(inputs.profile.major for inputs in profiles))

    async def stored(term):
        return (rows, date) if term == TERM else ([], None)

    async with httpx.AsyncClient(timeout=12, follow_redirects=True) as client:
        output.parent.mkdir(parents=True, exist_ok=True)
        snapshots_file = output.with_name("snapshots.json")
        if snapshots_file.exists():
            snapshots = {major: TermSnapshot.model_validate(data)
                         for major, data in json.loads(snapshots_file.read_text()).items()}
        else:
            snapshots = {}
        missing = [major for major in programs if major not in snapshots]
        if missing:
            loaded = await asyncio.gather(*(fetch_snapshot(client, TERM, major, POLICY_RECORDS, stored=stored)
                                            for major in missing))
            snapshots.update(zip(missing, loaded, strict=True))
            snapshots_file.write_text(json.dumps({major: s.model_dump(mode="json") for major, s in snapshots.items()}))
        workflow = PlanningWorkflow()
        rule_hashes = {
            major: sha256(json.dumps([r.model_dump(mode="json") for r in snapshot.requirements],
                                     sort_keys=True).encode()).hexdigest()
            for major, snapshot in snapshots.items()
        }
        limit = asyncio.Semaphore(5)

        async def model_call(fn, *args, **kwargs):
            for attempt in range(3):
                try:
                    async with limit:
                        return await fn(*args, **kwargs)
                except (TimeoutError, APIConnectionError, APITimeoutError, RateLimitError):
                    if attempt == 2:
                        raise
                    await asyncio.sleep(2 * (attempt + 1))

        checkpoint = output.with_name("baselines.json")
        saved = json.loads(checkpoint.read_text()) if checkpoint.exists() else {}

        async def prepare(index, inputs):
            snapshot = snapshots[inputs.profile.major]
            trace = RunTrace("columbia-benchmark")
            token = active_trace.set(trace)
            try:
                proposals = workflow.prepare(inputs, snapshot)
                key = json.dumps([baseline_model, ONE_SHOT_VERSION, ONE_SHOT_PROMPT, snapshot.id, rule_hashes[snapshot.major],
                                  inputs.model_dump(mode="json")],
                                 sort_keys=True)
                if key in saved:
                    baseline = OneShotResult.model_validate(saved[key])
                else:
                    baseline = await model_call(generate_one_shot, baseline_model, inputs, snapshot, workflow)
                    saved[key] = baseline.model_dump(mode="json")
                    checkpoint.write_text(json.dumps(saved))
                print(f"{index + 1:02}: One Shot {', '.join(baseline.validation_errors) or 'passed hard validation'}", flush=True)
                return inputs, snapshot, trace, proposals, baseline
            finally:
                active_trace.reset(token)

        batches = await asyncio.gather(*(prepare(i, inputs) for i, inputs in enumerate(profiles)))
        instructor_sections = {}
        for _, _, _, prepared, baseline in batches:
            relevant = list(baseline.candidate.sections)
            if not isinstance(prepared, Blocked):
                relevant.extend(s for candidate in prepared[1] for s in candidate.sections)
            for section in relevant:
                if section.instructor:
                    instructor_sections[section.id] = section
        pairs = {}
        for section in instructor_sections.values():
            pairs.setdefault((section.course_id, section.instructor), []).append(section)
        pairs = list(pairs.values())
        reviews = []
        review_warnings = []
        for start in range(0, len(pairs), REVIEW_PAIR_LIMIT):
            matched, warnings = await fetch_reviews(client, [s for group in pairs[start:start + REVIEW_PAIR_LIMIT] for s in group])
            reviews.extend(matched)
            review_warnings.extend(warnings)
        print(f"CULPA: {len(pairs)} course/instructor pairs, {len(reviews)} matched section-review records", flush=True)

        async def compare(index, batch):
            inputs, snapshot, trace, prepared, baseline = batch
            ranked_sections = [] if isinstance(prepared, Blocked) else plan_review_sections(prepared[1])
            live_pairs = set(list(dict.fromkeys((s.course_id, s.instructor) for s in ranked_sections if s.instructor))[:REVIEW_PAIR_LIMIT])
            live_ids = {s.id for s in ranked_sections if (s.course_id, s.instructor) in live_pairs}
            live_reviews = [r for r in reviews if r.section_id in live_ids]
            enriched = snapshot.model_copy(update={"reviews": live_reviews})
            token = active_trace.set(trace)
            try:
                primary = prepared if isinstance(prepared, Blocked) else workflow.finish(inputs, enriched, prepared)
                # An empty proposal receives the same hard validation as any other schedule.
                candidate = Candidate(id="no-proposal", sections=[], credits=0) if isinstance(primary, Blocked) else primary.recommended.candidate
                sections = [*candidate.sections, *baseline.candidate.sections]
                review_ids = {s.id for s in sections}
                focused = [r for r in reviews if r.section_id in review_ids]
                verdict = await model_call(judge_schedules, judge_model, candidate, baseline, inputs, enriched, workflow,
                                           focused, community_evidence(sections), primary_first=index % 2 == 0)
                reverse = None
                advisor = None
                if electives:
                    reverse = await model_call(judge_schedules, judge_model, candidate, baseline, inputs, enriched, workflow,
                                               focused, community_evidence(sections), primary_first=index % 2 != 0)
                if review_model and not isinstance(primary, Blocked):
                    selected, advisor = await model_call(advisor_review, review_model, primary, inputs, enriched, live_reviews)
                    if selected.id != candidate.id:
                        comparison = OneShotResult(candidate=candidate, rationale="", validation_errors=[])
                        compared_sections = [*selected.sections, *candidate.sections]
                        compared_ids = {s.id for s in compared_sections}
                        advisor_checks = await asyncio.gather(*(
                            model_call(judge_schedules, judge_model, selected, comparison, inputs, enriched, workflow,
                                       [r for r in reviews if r.section_id in compared_ids], community_evidence(compared_sections),
                                       primary_first=first) for first in (True, False)
                        ))
                        advisor.update({"sections": [public_section(s) for s in selected.sections],
                                        "judgments": [check.model_dump(mode="json") for check in advisor_checks]})
                path = write_trace("traces", trace.report(200))
                print(f"{index + 1:02}: judged {verdict.primary.score:.1f} / {verdict.one_shot.score:.1f}", flush=True)
                return {
                    "case": index + 1, "request": inputs.model_dump(mode="json"), "snapshot": snapshot.id,
                    "catalog_observed_at": date.isoformat() if date else None,
                    "primary": [public_section(s) for s in candidate.sections],
                    "baseline": [public_section(s) for s in baseline.candidate.sections],
                    "primary_blocked": primary.codes if isinstance(primary, Blocked) else [],
                    "primary_rationale": [] if isinstance(primary, Blocked) else primary.recommended.rationale,
                    "baseline_rationale": baseline.rationale, "judge": verdict.model_dump(mode="json"),
                    **({"judge_reversed": reverse.model_dump(mode="json")} if reverse else {}),
                    **({"advisor": advisor} if advisor else {}),
                    "instructor_sections_matched": len({r.section_id for r in focused}),
                    "trace_id": path.stem,
                }
            finally:
                active_trace.reset(token)

        output.parent.mkdir(parents=True, exist_ok=True)
        metadata = {"term": TERM, "model": judge_model, "baseline_model": baseline_model, "baseline_version": ONE_SHOT_VERSION,
                    "planner_scoring_version": SCORING_VERSION, "judge_evidence_version": "verified-coursework-v2",
                    "baseline_effort": "medium" if baseline_model.startswith("gpt-6") else None,
                    "catalog": "Supabase planner schema",
                    "directory_rows": len(rows), "profiles": len(profiles),
                    "suite": "elective-profiles-v1" if electives else "shared",
                    "review_model": review_model,
                    "as_of": datetime.now(timezone.utc).isoformat(),
                    "review_pairs": len(pairs), "review_warnings": sorted(set(review_warnings))}
        previous = json.loads(output.read_text()) if output.exists() else {}
        existing = previous.get("cases", []) if all(
            previous.get("metadata", {}).get(field) == metadata[field]
            for field in ("baseline_model", "model", "baseline_version", "planner_scoring_version", "judge_evidence_version", "suite", "review_model")
        ) else []
        outcomes = {item["case"]: item for item in existing
                    if 1 <= item["case"] <= len(batches)
                    and item["request"] == batches[item["case"] - 1][0].model_dump(mode="json")
                    and item["snapshot"] == batches[item["case"] - 1][1].id}

        async def save_comparison(index, batch):
            if index + 1 not in outcomes:
                outcomes[index + 1] = await compare(index, batch)
                output.write_text(json.dumps({"metadata": metadata,
                                              "cases": [outcomes[i] for i in sorted(outcomes)]}, indent=2) + "\n")

        await asyncio.gather(*(save_comparison(i, batch) for i, batch in enumerate(batches)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(".planner/evaluation/columbia-results.json"))
    parser.add_argument("--electives", action="store_true", help="Evaluate the held-out elective profiles in both judge orders.")
    parser.add_argument("--review-model", help="Also evaluate a single advisor review of validated alternatives.")
    args = parser.parse_args()
    asyncio.run(benchmark(args.output, electives=args.electives, review_model=args.review_model))
