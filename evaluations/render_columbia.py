"""Render the completed synthetic benchmark into the repository report."""
from collections import Counter
import json
from pathlib import Path
from statistics import mean

PROGRAM = {"SEAS-CS-BS": "SEAS CS", "CC-PSYC-BA": "CC Psychology", "CC-POLS-BA": "CC Political Science"}
YEAR = {1: "First-year", 2: "Sophomore", 3: "Junior", 4: "Senior"}


def passed(row, side):
    return not row["judge"][side]["validation_errors"]


def grade(row, side):
    return f'{row["judge"][side]["score"]:.1f}'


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
    return f"{count} courses · {credits:g} credits · {credit_fit}; {count_fit}"


def render(data, first_pass=None):
    rows = data["cases"]
    metadata = data["metadata"]
    if len(rows) != 20:
        raise ValueError("The public report requires all 20 comparisons.")
    both_valid = [row for row in rows if passed(row, "primary") and passed(row, "one_shot")]
    wins = Counter(result_label(row) for row in rows)
    both_win = Counter(result_label(row) for row in both_valid)
    lines = [
        "# Columbia Schedule Planner evaluation",
        "",
        f'**{len(rows)} synthetic profiles across {len(PROGRAM)} majors** · Spring 2027 · '
        f'`{metadata["model"]}` for One Shot and the independent blind judge.',
        "",
        "| Outcome | Planner | One Shot |",
        "|---|---:|---:|",
        f"| Passed all implemented hard checks | {sum(passed(r, 'primary') for r in rows)}/20 | "
        f"{sum(passed(r, 'one_shot') for r in rows)}/20 |",
        f"| Won overall | {wins['Planner']} | {wins['One Shot']} |",
        f"| Mean capped judge score | {mean(r['judge']['primary']['score'] for r in rows):.2f} | "
        f"{mean(r['judge']['one_shot']['score'] for r in rows):.2f} |",
        f"| Wins among the {len(both_valid)} pairs where both passed | {both_win['Planner']} | {both_win['One Shot']} |",
        "",
        f"{wins['Tie']} ties and {wins['Neither']} cases where neither schedule passed." + (
            f" {both_win['Tie']} of the pairs where both passed were ties." if both_valid else
            " The win count follows from validation because no pair had two eligible schedules."),
        "",
        "| Major | Planner passes | One Shot passes |",
        "|---|---:|---:|",
    ]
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
        "A pre-release comparison surfaced a Political Science proposal that relied on seminars requiring "
        "instructor permission. The final validation treats unverified seminar permission as a hard failure. "
        "The same restriction applies to the covered Psychology seminar ranges.",
        "",
        "## Method",
        "",
        "Each case gives both systems the same term, synthetic completed courses, academic year, planned graduation, "
        "subject interest, credit cap and availability. "
        + ("These stored cases did not specify a course count. " if all(
            row["request"]["profile"].get("course_count") is None for row in rows
        ) else "The profiles use alternating synthetic four- and five-course preferences. ")
        + "The planner ran its normal bounded candidate workflow. "
        "One Shot received the same frozen section pool and made one proposal. The same deterministic validator "
        "checked both results. The separate judge received sections and evidence as randomly ordered A/B, with "
        "generator identities and reasoning omitted.",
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
        "| Case | Program | Year | Interest | Preferred courses | Planner load | One Shot load | Planner | One Shot | Matched instructor sections¹ | Winner |",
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
                  "| Case | Graduation | Credit range | Preferred courses | Availability, ET | Selected history | Trace ID |",
                  "|---:|---|---|---:|---|---|---|"])
    for row in rows:
        profile = row["request"]["profile"]
        interval = row["request"]["busy_blocks"][0]
        availability = f'{interval["start"][:10]}, {interval["start"][11:16]}–{interval["end"][11:16]} busy'
        if profile["earliest_start"]:
            availability += f'; earliest {profile["earliest_start"][:5]}'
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


if __name__ == "__main__":
    source = Path(".planner/evaluation/columbia-results.json")
    initial = source.with_name("columbia-first-pass.json")
    first_pass = json.loads(initial.read_text()) if initial.exists() else None
    Path("docs/columbia-evaluation.md").write_text(render(json.loads(source.read_text()), first_pass))
