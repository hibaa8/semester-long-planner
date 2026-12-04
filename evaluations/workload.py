"""Compare ten workload profiles with two anonymized judge orderings per pair."""

import argparse
import asyncio
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
from statistics import mean, median
from time import perf_counter

import httpx
from openai import APIConnectionError, APITimeoutError, RateLimitError

from evaluations.columbia import profile_for
from planner.comparison import RUBRIC, generate_one_shot, judge_schedules
from planner.config import DEFAULT_MODEL, load_settings
from planner.coursework import assess_workload, community_evidence
from planner.schema import Blocked, Candidate, Review, ReviewContext, TermSnapshot
from planner.sources import fetch_reviews
from planner.tracing import RunTrace, active_trace, write_trace
from planner.workflow import PlanningWorkflow, eligible_sections

CASES = [
    ((0, 1, "discrete mathematics", 16), "balanced"),
    ((0, 2, "AI", 18), "light"),
    ((0, 3, "machine learning", 18), "challenging"),
    ((0, 4, "visualization", 17), "balanced"),
    ((1, 1, "psychology", 15), "light"),
    ((1, 2, "cognition", 16), "challenging"),
    ((1, 3, "research methods", 18), "balanced"),
    ((2, 1, "american politics", 16), "light"),
    ((2, 2, "international politics", 17), "balanced"),
    ((2, 4, "international relations", 17), "challenging"),
]


def review_context(candidate, reviews):
    groups = defaultdict(list)
    for review in reviews:
        groups[review.section_id].append(review)
    return [ReviewContext(section_id=s.id, reviews=groups[s.id]) for s in candidate.sections]


def workload_summary(candidate, reviews, preference):
    groups = review_context(candidate, reviews)
    fit, rationale = assess_workload(candidate, groups, preference)
    credit_sections = {section.id for section in candidate.sections if section.credits}
    covered = sum(item.section_id in credit_sections and any(r.heavy is not None for r in item.reviews) for item in groups)
    return {"fit": fit, "reviewed": covered, "total": len(credit_sections), "notes": rationale}


async def evidence(pools, cache, snapshot_ids):
    if cache.exists():
        data = json.loads(cache.read_text())
        if data["snapshots"] == snapshot_ids:
            return [Review.model_validate(review) for review in data["reviews"]], data["warnings"], data["pairs"]
    sections = {s.id: s for pool in pools for s in pool if s.instructor}
    pairs = defaultdict(list)
    for section in sorted(sections.values(), key=lambda s: s.id):
        pairs[section.course_id, section.instructor].append(section)
    groups = list(pairs.values())
    reviews, warnings = [], set()
    async with httpx.AsyncClient(timeout=8, follow_redirects=False) as client:
        for index in range(0, len(groups), 12):
            found, issues = await fetch_reviews(client, [section for group in groups[index:index + 12] for section in group])
            reviews.extend(found)
            warnings.update(issues)
    data = {"reviews": [r.model_dump(mode="json") for r in reviews], "warnings": sorted(warnings),
            "pairs": len(pairs), "snapshots": snapshot_ids}
    cache.write_text(json.dumps(data) + "\n")
    return reviews, data["warnings"], data["pairs"]


async def compare(args):
    load_settings()
    snapshots = {major: TermSnapshot.model_validate(data)
                 for major, data in json.loads(args.snapshots.read_text()).items()}
    inputs = [profile_for(i, spec) for i, (spec, _) in enumerate(CASES)]
    for case, (_, load) in zip(inputs, CASES):
        case.profile.preferred_workload = load
    pools = [eligible_sections(snapshots[case.profile.major].sections, case) for case in inputs]
    args.output.mkdir(parents=True, exist_ok=True)
    snapshot_ids = {major: snapshot.id for major, snapshot in snapshots.items() if any(x.profile.major == major for x in inputs)}
    reviews, warnings, pair_count = await evidence(pools, args.output / "reviews.json", snapshot_ids)
    model = args.model or os.getenv("PLANNER_EVALUATION_MODEL") or os.getenv("PLANNER_OPENAI_MODEL") or DEFAULT_MODEL
    print(f"{len(inputs)} cases. {len(reviews)} matched CULPA records from {pair_count} eligible course/instructor pairs.", flush=True)
    workflow = PlanningWorkflow()
    concurrency = asyncio.Semaphore(4)
    metadata = {"model": model, "snapshots": snapshot_ids, "pairs": pair_count, "warnings": warnings,
                "catalog_observations": {major: snapshots[major].warnings[0] if snapshots[major].warnings else ""
                                         for major in snapshot_ids}}
    results_file = args.output / "results.json"
    stored = json.loads(results_file.read_text()) if results_file.exists() else {}
    if stored and stored["metadata"] != metadata:
        raise ValueError("The output directory contains a run with different model or evidence.")
    results = {item["case"]: item for item in stored.get("cases", [])
               if item["profile"] == inputs[item["case"] - 1].profile.model_dump(mode="json")}

    async def model_call(fn, *args, **kwargs):
        for attempt in range(3):
            try:
                async with concurrency:
                    return await fn(*args, **kwargs)
            except (TimeoutError, APIConnectionError, APITimeoutError, RateLimitError):
                if attempt == 2:
                    raise
                await asyncio.sleep(attempt + 1)

    async def run(index, case, pool):
        if index in results:
            return
        snapshot = snapshots[case.profile.major]
        enriched = snapshot.model_copy(update={"reviews": reviews})
        trace = RunTrace("columbia-workload-evaluation")
        token = active_trace.set(trace)
        try:
            started = perf_counter()
            primary = workflow.run(case, enriched)
            latency = round(perf_counter() - started, 3)
            candidate = (Candidate(id="no-schedule", sections=[], credits=0)
                         if isinstance(primary, Blocked) else primary.recommended.candidate)
            baseline = await model_call(generate_one_shot, model, case, enriched, workflow,
                                        section_pool=pool, section_limit=None, workload_reviews=reviews)
            sections = [*candidate.sections, *baseline.candidate.sections]
            focused = [r for r in reviews if r.section_id in {s.id for s in sections}]
            # Alternate which order is run first, and use both orders for every pair.
            judgments = await asyncio.gather(*(
                model_call(judge_schedules, model, candidate, baseline, case, enriched, workflow,
                           focused, community_evidence(sections), primary_first=order, baseline_pool_truncated=False)
                for order in (index % 2 == 1, index % 2 == 0)
            ))
            path = write_trace("traces", trace.report(200))
            results[index] = {
                "case": index, "profile": case.profile.model_dump(mode="json"), "pool_sections": len(pool),
                "planner_seconds": latency, "trace": path.name,
                "primary": [s.course_id for s in candidate.sections],
                "one_shot": [s.course_id for s in baseline.candidate.sections],
                "credits": {"primary": candidate.credits, "one_shot": baseline.candidate.credits},
                "workload": {side: workload_summary(choice, focused, case.profile.preferred_workload)
                             for side, choice in (("primary", candidate), ("one_shot", baseline.candidate))},
                "judge_orders": [j.model_dump(mode="json") for j in judgments],
            }
            results_file.write_text(json.dumps({"metadata": metadata, "cases": [results[i] for i in sorted(results)]},
                                               indent=2) + "\n")
            print(f"Case {index:02}: {display_score(results[index], 'primary')} vs {display_score(results[index], 'one_shot')}",
                  flush=True)
        finally:
            active_trace.reset(token)

    await asyncio.gather(*(run(index, case, pool) for index, (case, pool) in enumerate(zip(inputs, pools), 1)))
    args.report.write_text(render(metadata, [results[i] for i in sorted(results)]))


def score(row, side):
    return mean(order[side]["score"] for order in row["judge_orders"])


def display_score(row, side):
    return f"{score(row, side):.2f}"


def valid(row, side):
    return not row["judge_orders"][0][side]["validation_errors"]


def label(row, side):
    summary = row["workload"][side]
    fit = 'Unknown' if summary['fit'] is None else f"{summary['fit']:.0%}"
    return f"{display_score(row, side)} · {'pass' if valid(row, side) else 'fail'} · {fit} ({summary['reviewed']}/{summary['total']})"


def render(metadata, rows):
    sides = ("primary", "one_shot")
    comparable = [row for row in rows if all(valid(row, side) for side in sides)]
    labels = {"primary": "Planner", "one_shot": "One Shot", "tie": "Tie", "neither": "Neither"}

    def overall(row):
        first, second = ((valid(row, side), score(row, side)) for side in sides)
        if not first[0] and not second[0]:
            return "neither"
        if first == second:
            return "tie"
        return "primary" if first > second else "one_shot"

    def label_effect(side):
        return mean(
            next(order[side]["score"] for order in row["judge_orders"] if order[side]["label"] == "A")
            - next(order[side]["score"] for order in row["judge_orders"] if order[side]["label"] == "B")
            for row in comparable
        )

    def workload_coverage(side):
        passing = [row["workload"][side] for row in rows if valid(row, side)]
        return f"{sum(item['reviewed'] for item in passing)}/{sum(item['total'] for item in passing)}"

    wins = Counter(overall(row) for row in rows)
    disagreement = sum(row["judge_orders"][0]["winner"] != row["judge_orders"][1]["winner"] for row in comparable)
    gaps = {side: Counter(field for row in comparable for field in RUBRIC
                          if mean(grade[side]["marks"][field]["score"] for grade in row["judge_orders"]) < 10)
            for side in sides}
    lines = [
        "# Workload evaluation", "",
        f"{len(rows)} synthetic students across Engineering Computer Science, Columbia College Psychology, and "
        f"Columbia College Political Science. Spring 2027 sections came from frozen public Bulletin and Directory snapshots. "
        f"Both generators used the same eligible pool and matched CULPA evidence. The model was `{metadata['model']}`.", "",
        "| Metric | Planner | One Shot |", "|---|---:|---:|",
        f"| Passed hard validation | {sum(valid(r,'primary') for r in rows)}/{len(rows)} | {sum(valid(r,'one_shot') for r in rows)}/{len(rows)} |",
        f"| Mean score, including invalid proposals | {mean(score(r,'primary') for r in rows):.2f} | {mean(score(r,'one_shot') for r in rows):.2f} |",
    ]
    if comparable:
        lines.append(f"| Mean score where both passed ({len(comparable)}) | "
                     f"{mean(score(r,'primary') for r in comparable):.2f} | {mean(score(r,'one_shot') for r in comparable):.2f} |")
        lines.append(f"| Mean score as A minus score as B, both passed | "
                     f"{label_effect('primary'):+.2f} | {label_effect('one_shot'):+.2f} |")
    lines.extend([
        "| Workload-rated courses across passing schedules | "
        f"{workload_coverage('primary')} | {workload_coverage('one_shot')} |",
        "| Workload fit could be established among passing schedules | "
        + " | ".join(str(sum(valid(r, side) and r["workload"][side]["fit"] is not None for r in rows))
                     for side in sides) + " |", "",
        f"Overall outcomes: {wins['primary']} planner wins, {wins['one_shot']} One Shot wins, "
        f"{wins['tie']} {'tie' if wins['tie'] == 1 else 'ties'}, {wins['neither']} pairs with two invalid proposals. "
        f"The individual judge verdict changed when A/B order was reversed in {disagreement}/{len(comparable)} "
        f"pairs where both passed.", "",
        f"Planner search and ranking took a median of {median(r['planner_seconds'] for r in rows):.3f} s, "
        f"with a slowest case of {max(r['planner_seconds'] for r in rows):.3f} s. This excludes catalog and review collection.", "",
        "## Cases", "",
        "| Case | Major/year | Target workload | Preferred courses | Planner courses | One Shot courses | Planner score · validation · fit (coverage) | One Shot score · validation · fit (coverage) | Outcome |",
        "|---:|---|---|---:|---:|---:|---|---|---|",
    ])
    for row in rows:
        p = row["profile"]
        lines.append(f"| {row['case']} | {p['major']} · {p['year']} | {p['preferred_workload']} | "
                     f"{p.get('course_count') or '—'} | {len(set(row['primary']))} | {len(set(row['one_shot']))} | "
                     f"{label(row,'primary')} | "
                     f"{label(row,'one_shot')} | {labels[overall(row)]} |")
    lines.extend(["", "## Schedules and evidence", "",
                  "| Case | Planner | One Shot |", "|---:|---|---|"])
    for row in rows:
        choices = [f"{row['credits'][side]:g} credits · {', '.join(row[side]) or 'No proposal'}"
                   for side in sides]
        lines.append(f"| {row['case']} | {' | '.join(choices)} |")
    lines.extend(["", "Catalog observations from the frozen source files.", ""])
    lines.extend(f"- {major}. {observation}" for major, observation in metadata["catalog_observations"].items())
    lines.extend(["", "## Gaps", "",
                  "Verified issues are listed separately from the judge’s ratings. For each criterion below 10, "
                  "the table gives the two order-specific ratings. Workload coverage counts courses with a "
                  "rated review, and the workload-fit percentage comes from the evidence range.", "",
                  "| Case | Planner deductions | One Shot deductions |", "|---:|---|---|"])
    def deductions(row, side):
        errors = row["judge_orders"][0][side]["validation_errors"]
        items = [f"**Validation** {', '.join(error.lower().replace('_', ' ') for error in errors)}"] if errors else []
        for field in RUBRIC:
            marks = [order[side]["marks"][field] for order in row["judge_orders"]]
            if any(mark["score"] < 10 for mark in marks):
                ratings = ", ".join(str(mark["score"]) for mark in marks)
                items.append(f"{field.replace('_',' ').title()} {ratings}")
        return "; ".join(items) or "None"
    for row in rows:
        lines.append(f"| {row['case']} | {deductions(row,'primary')} | {deductions(row,'one_shot')} |")
    errors = Counter(error for row in rows for error in row["judge_orders"][0]["one_shot"]["validation_errors"])
    if errors:
        lines.extend(["", "One Shot validation deductions included " +
                      ", ".join(f"{error.lower().replace('_', ' ')} ({count})" for error, count in errors.most_common())
                      + ". One schedule can have multiple errors."])
    if comparable:
        lines.extend(["", "Among pairs where both passed, deductions were most frequent in "
                      + ", ".join(f"{labels[side]} {gaps[side].most_common(1)[0][0].replace('_', ' ')} "
                                  f"({gaps[side].most_common(1)[0][1]}/{len(comparable)})"
                                  for side in sides if gaps[side]) + "."])
    lines.extend(["", "## Method and limits", "",
                  f"- The benchmark requested matching reviews for {metadata['pairs']} eligible course/instructor pairs. "
                  "Missing or inconclusive reviews leave workload fit unknown. Forum reports appear as anecdotal context.",
                  "- Each judge received A and B in a fresh call. The ordering was reversed for the second call, and "
                  "the two scores were averaged after the same deterministic validator checked both sides. "
                  "Generator names and rationales were withheld. Reversing labels checks order sensitivity. "
                  "A single judge model can still have shared preferences across both calls.",
                  "- Both systems had the same eligible section IDs and matched reviews. The planner also "
                  "matches interests against catalog descriptions. The single-response baseline received "
                  "structured catalog section records with titles, prerequisites, and meetings.",
                  "- The workload criterion weighs 25%. Calendar, degree progression, and preferences weigh 30%, "
                  "25%, and 20%. The same hard error caps both schedules at 4/10 and prevents an invalid schedule "
                  "from defeating a valid one.",
        "- This measures the implemented rules and the judge’s ratings on ten cases. A graduation audit "
        "requires a complete academic record. The catalog is a snapshot and seat availability may change.", "",
                  "## Repeat the checks", "",
                  "With a frozen set of term snapshots, run the evaluation and the offline guest-state stress test.", "",
                  "```sh",
                  "PYTHONPATH=. .venv/bin/python evaluations/workload.py --snapshots /path/to/snapshots.json",
                  "PLANNER_ENV_FILE=/dev/null PYTHONPATH=. .venv/bin/python evaluations/stress.py",
                  "```", "",
                  "[Engineering CS Bulletin](https://bulletin.columbia.edu/columbia-engineering/academic-departments-programs/computer-science/undergraduate-programs/computer-science-bs/) · "
                  "[Psychology Bulletin](https://bulletin.columbia.edu/columbia-college/departments-instruction/psychology/) · "
                  "[Political Science Bulletin](https://bulletin.columbia.edu/columbia-college/departments-instruction/political-science/) · "
                  "[CULPA](https://culpa.info/)", ""])
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshots", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path(".planner/evaluation-workload"))
    parser.add_argument("--report", type=Path, default=Path("docs/workload-evaluation.md"))
    parser.add_argument("--model")
    asyncio.run(compare(parser.parse_args()))
