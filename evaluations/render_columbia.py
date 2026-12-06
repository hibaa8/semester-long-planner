"""Render the completed synthetic benchmark into the repository report."""
import argparse
from collections import Counter
from datetime import datetime, time
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path

PROGRAM = {"SEAS-CS-BS": "SEAS CS", "CC-PSYC-BA": "CC Psychology", "CC-POLS-BA": "CC Political Science"}
YEAR = {1: "First-year", 2: "Sophomore", 3: "Junior", 4: "Senior"}


def passed(row, side):
    return not row["judge"][side]["validation_errors"]


def grade(row, side):
    return f'{row["judge"][side]["score"]:.1f}'


def mean_grade(rows, side):
    total = sum(Decimal(str(row["judge"][side]["score"])) for row in rows)
    return (total / len(rows)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def schedule_overlap(rows):
    course_matches = section_matches = 0
    overlap = []
    for row in rows:
        planner, one_shot = (row[key] for key in ("primary", "baseline"))
        a, b = ({section["course"] for section in sections if section["credits"]} for sections in (planner, one_shot))
        course_matches += bool(a and a == b)
        section_matches += bool(planner and {s["id"] for s in planner} == {s["id"] for s in one_shot})
        overlap.append(len(a & b) / len(a | b) if a or b else 0)
    return {"identical_course_lists": course_matches, "identical_section_lists": section_matches,
            "mean_course_overlap": round(sum(overlap) / len(rows), 3)}


def result_label(row):
    return {"primary": "Planner", "one_shot": "One Shot", "tie": "Tie", "neither": "Neither"}[row["judge"]["winner"]]


def score_cell(row, side):
    checks = row["judge"][side]["validation_errors"]
    status = "Pass" if not checks else ", ".join(check.lower().replace("_", " ") for check in checks)
    return f"{grade(row, side)} · {status}"


def section_text(sections):
    return "<br>".join(f'{s["course"]} · {s["instructor"] or "Instructor pending"}' for s in sections) or "No sections"


def load_text(sections, profile):
    count = len({section["course"] for section in sections if section["credits"] > 0})
    credits = sum(section["credits"] for section in sections)
    credit_fit = "credits in range" if profile["min_credits"] <= credits <= profile["max_credits"] else "credits out of range"
    preferred = profile.get("course_count")
    count_fit = ("count matches" if preferred == count else "count differs") if preferred is not None else "count not specified"
    return f"{count} courses · {credits:g} credits · {credit_fit} · {count_fit}"


def render(data, first_pass=None):
    rows = data["cases"]
    metadata = data["metadata"]
    if len(rows) != 20:
        raise ValueError("The public report requires all 20 comparisons.")
    both_valid = [row for row in rows if passed(row, "primary") and passed(row, "one_shot")]
    overlap = schedule_overlap(rows)
    wins = Counter(result_label(row) for row in rows)
    both_win = Counter(result_label(row) for row in both_valid)
    baseline_model = metadata.get("baseline_model", metadata["model"])
    effort = f' ({metadata["baseline_effort"]} reasoning)' if metadata.get("baseline_effort") else ""
    order = "with A/B order alternating by case" if metadata.get("baseline_version") else "in random A/B order"
    lines = [
        "# Columbia Schedule Planner evaluation",
        "",
        f'**{len(rows)} synthetic profiles across {len(PROGRAM)} majors** · Spring 2027 · '
        f'One Shot used `{baseline_model}`{effort}. The independent blind judge used `{metadata["model"]}`.',
        "",
        "| Outcome | Planner | One Shot |",
        "|---|---:|---:|",
        f"| Passed hard validation | {sum(passed(r, 'primary') for r in rows)}/20 | "
        f"{sum(passed(r, 'one_shot') for r in rows)}/20 |",
        f"| Won overall | {wins['Planner']} | {wins['One Shot']} |",
        f"| Mean capped judge score | {mean_grade(rows, 'primary')} | {mean_grade(rows, 'one_shot')} |",
    ]
    if 0 < len(both_valid) < len(rows):
        lines.append(f"| Wins among the {len(both_valid)} pairs where both passed | {both_win['Planner']} | {both_win['One Shot']} |")
    lines.extend([
        "",
        f"Ties: {wins['Tie']}. Cases where neither schedule passed: {wins['Neither']}.",
        f"Identical course lists: {overlap['identical_course_lists']}/{len(rows)}. Identical sections: "
        f"{overlap['identical_section_lists']}/{len(rows)}. Mean course overlap (shared courses divided by the union): "
        f"{overlap['mean_course_overlap']:.0%}.",
        "",
        "| Major | Planner passes | One Shot passes |",
        "|---|---:|---:|",
    ])
    for major, name in PROGRAM.items():
        cases = [r for r in rows if r["request"]["profile"]["major"] == major]
        lines.append(f"| {name} | {sum(passed(r, 'primary') for r in cases)}/{len(cases)} | "
                     f"{sum(passed(r, 'one_shot') for r in cases)}/{len(cases)} |")
    if first_pass:
        before = sum(passed(r, "primary") for r in first_pass["cases"])
        after = sum(passed(r, "primary") for r in rows)
        lines.extend(["", f"The initial planner search returned {before}/20 passing schedules. "
                      f"After checking hard availability while building combinations and trying a feasible "
                      f"credit load before the preferred course count, the final run returned {after}/20. "
                      "The Validator still independently checked each completed schedule."])
    lines.extend([
        "",
        "## Method",
        "",
        "Each case gives both systems the same term, synthetic completed courses, academic year, planned graduation, "
        "subject interest, credit cap and availability. "
        + ("These stored cases did not specify a course count. " if all(
            row["request"]["profile"].get("course_count") is None for row in rows
        ) else "The profiles use alternating synthetic four- and five-course preferences. ")
        + "The planner ran its normal bounded candidate workflow. "
        "One Shot received eligible courses from the same catalog, including the student's completed courses as history. "
        "It selected one course list. The app matched those courses to sections and the same deterministic validator "
        f"checked both schedules. The separate judge received sections and evidence {order}. "
        "Generator identities and reasoning were withheld from the judge.",
        "",
        "The judge scored calendar fit (30%), workload (25%), degree progression (25%) and preferences (20%). "
        "A hard failure caps the score at 4/10 and disqualifies the schedule from winning. A missing planner "
        "proposal is an empty schedule for validation and judging, with its search failure recorded separately. "
        "The pass rate measures checks implemented in this app. Judge scores measure model preference "
        "and hard-check penalties. Independent accuracy labels and graduation certification were outside this run.",
        "",
        f'The hosted catalog was read from Supabase. Its observation timestamp was `{rows[0]["catalog_observed_at"]}`. '
        f'The review lookup considered {metadata["review_pairs"]} distinct course/instructor pairs. Providers sometimes '
        "returned no exact match, so professor names were supplied from the catalog and unsupported review claims "
        "received no evidence. Columbia's program guidance was fetched and shared with both sides.",
        "",
        "[SEAS Computer Science](https://bulletin.columbia.edu/columbia-engineering/academic-departments-programs/computer-science/undergraduate-programs/computer-science-bs/) · "
        "[Columbia College Psychology](https://bulletin.columbia.edu/columbia-college/departments-instruction/psychology/) · "
        "[Columbia College Political Science](https://bulletin.columbia.edu/columbia-college/departments-instruction/political-science/) · "
        "[College regulations](https://bulletin.columbia.edu/columbia-college/regulations/)",
        "",
        "## Twenty-case scorecard",
        "",
        "| Case | Program | Year | Interest | Requested courses | Planner load | One Shot load | Planner | One Shot | Matched instructor sections¹ | Winner |",
        "|---:|---|---|---|---:|---|---|---|---|---:|---|",
    ])
    for row in rows:
        profile = row["request"]["profile"]
        lines.append(f"| {row['case']:02} | {PROGRAM[profile['major']]} | {YEAR[profile['year']]} | "
                     f"{', '.join(profile['interests'])} | {profile.get('course_count') or '—'} | "
                     f"{load_text(row['primary'], profile)} | "
                     f"{load_text(row['baseline'], profile)} | {score_cell(row, 'primary')} | "
                     f"{score_cell(row, 'one_shot')} | {row['instructor_sections_matched']} | {result_label(row)} |")
    lines.extend(["", "¹ Distinct sections with matched CULPA evidence across both schedules.", "",
                  "## Schedules compared", "",
                  "| Case | Planner sections and instructors | One Shot sections and instructors |",
                  "|---:|---|---|"])
    for row in rows:
        lines.append(f"| {row['case']:02} | {section_text(row['primary'])} | {section_text(row['baseline'])} |")
    lines.extend(["", "## Synthetic inputs and trace IDs", "",
                  "The completed courses below are the relevant history supplied to both systems. "
                  "Each profile also has a synthetic 45-minute busy block. Where listed, the earliest "
                  "start applies throughout the term.", "",
                  "| Case | Graduation | Credit range | Requested courses | Availability, ET | Completed courses | Trace ID |",
                  "|---:|---|---|---:|---|---|---|"])
    for row in rows:
        profile = row["request"]["profile"]
        interval = row["request"]["busy_blocks"][0]
        availability = f'{interval["start"][:10]}, {interval["start"][11:16]}–{interval["end"][11:16]} busy'
        if profile["earliest_start"]:
            availability += f' · earliest {profile["earliest_start"][:5]}'
        lines.append(f"| {row['case']:02} | {profile['graduation_term']} | {profile['min_credits']:g}–"
                     f"{profile['max_credits']:g} | {profile.get('course_count') or '—'} | "
                     f"{availability} | {', '.join(profile['completed_courses'])} | "
                     f"`{row['trace_id']}` |")
    example = next((row for row in both_valid if row["case"] == 2), both_valid[0] if both_valid else rows[1])
    lines.extend(["", f"## Judge reasons for case {example['case']:02}", "",
                  "| Criterion | Planner | One Shot |", "|---|---|---|"])
    for field, name in (("calendar", "Calendar"), ("workload", "Workload"),
                        ("degree_fit", "Degree progression"), ("preferences", "Preferences")):
        a = example["judge"]["primary"]["marks"][field]
        b = example["judge"]["one_shot"]["marks"][field]
        safe = lambda reason: " ".join(reason.split()).replace("|", r"\|")
        lines.append(f"| {name} | {a['score']}/10 · {safe(a['reason'])} | {b['score']}/10 · {safe(b['reason'])} |")
    lines.extend(["", "## Limits and reproduction", "",
                  "- Three majors, twenty profiles, one term and one judge per profile. The planner was improved using these "
                  "same cases, so the final numbers describe a development benchmark. General accuracy requires "
                  "separate held-out profiles and independent labels.",
                  "- Rule coverage includes selected requirements and progression. School-wide degree audits, full major "
                  "subfields, credit overlaps, advisor exceptions, final exams, live seat guarantees and permission-based "
                  "sections require additional verification. Passing the validator means passing its implemented checks.",
                  "- Instructor assignments and availability may change. Review evidence is incomplete and student-reported. "
                  "The same available evidence was shared between both schedules.",
                  "- Each run writes a trace JSON in `traces/`. The resumable benchmark and its raw synthetic JSON "
                  "are reproducible with the hosted catalog and OpenAI configuration.", "",
                  "```sh", "PYTHONPATH=. .venv/bin/python evaluations/columbia.py",
                  ".venv/bin/python evaluations/render_columbia.py", "```", ""])
    return "\n".join(lines)


def shared_cases(data):
    schools = {"SEAS": "Columbia Engineering (SEAS)", "CC": "Columbia College"}
    majors = {"CS": "Computer Science", "PSYC": "Psychology", "POLS": "Political Science"}
    cases = []
    for row in data["cases"]:
        profile = row["request"]["profile"]
        school, major, _ = profile["major"].split("-")
        block = row["request"]["busy_blocks"][0]
        start, end = (datetime.fromisoformat(block[key]) for key in ("start", "end"))
        preferences = [f'Interests: {", ".join(profile["interests"])}',
                       f'{profile["min_credits"]:g}–{profile["max_credits"]:g} credits',
                       f'Busy {start:%b} {start.day}, {start:%-I:%M %p}–{end:%-I:%M %p} ET']
        if profile["earliest_start"]:
            first_class = time.fromisoformat(profile["earliest_start"])
            preferences.append(f"No classes before {first_class:%-I:%M %p}")
        courses = {name: [{"course": section["course"], "title": section["title"]}
                          for section in row[key] if section["credits"] > 0]
                   for name, key in (("planner", "primary"), ("one_shot", "baseline"))}
        cases.append({"case": row["case"], "school": schools[school], "major": majors[major], "year": profile["year"],
                      "course_count": profile["course_count"], "preferences": preferences,
                      "judgment": row["judge"], **courses})
    return {"metadata": {**data["metadata"], "schedule_overlap": schedule_overlap(data["cases"])}, "cases": cases}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(".planner/evaluation/columbia-results.json"))
    parser.add_argument("--shared", action="store_true", help="Write the public benchmark and per-case app data.")
    args = parser.parse_args()
    data = json.loads(args.source.read_text())
    initial = args.source.with_name("columbia-first-pass.json")
    first_pass = json.loads(initial.read_text()) if initial.exists() else None
    report = Path("docs/columbia-evaluation-degree-fit.md" if args.shared else "docs/columbia-evaluation.md")
    report.write_text(render(data, first_pass), encoding="utf-8")
    if args.shared:
        report.with_suffix(".json").write_text(json.dumps(shared_cases(data), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
