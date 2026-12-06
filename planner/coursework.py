"""Course workload evidence from matched reviews and public discussion."""

from collections import defaultdict
import re
from zoneinfo import ZoneInfo

from .preference_evidence import same_instructor
from .schema import Citation

COURSE_LEVEL_GUIDE = "https://bulletin.columbia.edu/general-studies/courses/key-to-course-listings/"
LEVEL_INTENSITY = (.12, .24, .38, .55, .69, .81, .88, .93, .97)
NEW_YORK = ZoneInfo("America/New_York")

CATALOG_EXPECTATIONS = (
    ("weekly problem sets", r"weekly (?:graded )?(?:problem sets|homework assignments)"),
    ("weekly readings", r"weekly (?:assigned )?(?:reading assignments|readings)"),
    ("weekly lab work", r"weekly (?:scheduled )?(?:lab sessions|lab work|laboratory sessions|laboratory work)"),
    ("hands-on projects", r"hands[- ]on (?:design )?projects"),
    ("group project", r"(?:team|group)[- ](?:design )?projects?"),
    ("lab reports", r"(?:lab|laboratory) reports"),
    ("scheduled lab", r"lect\s*:\s*[\d.]+\s*\.\s*lab\s*:\s*[1-9]"),
    ("research paper", r"(?:final|original|independent|a) research paper"),
    ("research project", r"(?:semester[- ]long|final|original|independent|a) research project"),
    ("final project", r"final (?:design |course )?project"),
    ("final exam", r"final (?:written )?(?:exam|examination)"),
    ("class discussions", r"(?:weekly|in[- ]class|student[- ]led) discussions"),
)


def catalog_expectations(description):
    """Extract explicit descriptions of course work and assessment format."""
    return [label for label, pattern in CATALOG_EXPECTATIONS
            if re.search(rf"\b{pattern}\b", description, re.I)]


# Public instructor and department pages. Historical material documents the
# listed offering only, and is never treated as a current workload rating.
PUBLISHED_COURSEWORK = {
    "COMS W3157": ("Jae Woo Lee", "Spring 2022", "https://www.cs.columbia.edu/~jae/3157/",
                   ("programming labs", "two midterms", "final exam")),
    "COMS W4170": ("Lydia Chilton", "Spring 2025", "https://coms4170.cs.columbia.edu/2025-spring/",
                   ("weekly assignments", "design feedback sections", "midterm and group final projects")),
    "COMS W4172": ("Steven Feiner", "Spring 2024", "https://graphics.cs.columbia.edu/courses/csw4172/syllabus-4172-24s.pdf",
                   ("programming assignments", "final project")),
    "MECE E3408": ("Sinisa Vukelic", "2025–26 syllabus booklet",
                   "https://www.me.columbia.edu/files/seas/content/2025-2026_mechanical_engineering_courses_syllabi.docx-compressed_1_1.pdf#page=28",
                   ("SolidWorks lab assignments", "homework")),
    "MECE E3420": (None, None, "https://www.me.columbia.edu/academics/undergraduate/senior-design",
                   ("team prototype design and fabrication",)),
    "MECE E3430": (None, None, "https://www.me.columbia.edu/academics/undergraduate/senior-design",
                   ("team prototype design and fabrication",)),
}


def published_coursework(section):
    record = PUBLISHED_COURSEWORK.get(section.course_id)
    if not record:
        return None
    instructor, offering, url, assignments = record
    if instructor and not same_instructor(section.instructor, instructor):
        return None
    label = f"{offering} public syllabus" if offering else "Department’s published course format"
    citation = Citation(id=f"coursework:{section.course_id}", kind="section", title=f"{section.course_id} · {label}", url=url)
    return label, assignments, citation


WEEKLY_HOURS = re.compile(
    r"\b(\d{1,2}(?:\.\d+)?)\s*(?:[–—-]\s*(\d{1,2}(?:\.\d+)?)\s*)?"
    r"(?:hours?|hrs?)\s*(?:/|per\s+|a\s+)(?:week|wk)\b", re.I,
)


def reported_weekly_hours(review):
    if not review.workload:
        return None
    matches = list(WEEKLY_HOURS.finditer(review.workload))
    if len(matches) != 1 or re.search(r"\b(?:up to|at least|less than|more than|maximum|minimum|peak)\b", review.workload, re.I):
        return None
    lo, hi = matches[0].groups()
    low, high = float(lo), float(hi or lo)
    return (low, high) if 0 < low <= high <= 60 else None


def peak_weekly_class_hours(sections):
    if not sections or any(not section.meetings for section in sections):
        return None
    weeks = defaultdict(float)
    for section in sections:
        for meeting in section.meetings:
            week = meeting.start.astimezone(NEW_YORK).isocalendar()[:2]
            weeks[week] += (meeting.end - meeting.start).total_seconds() / 3600
    return max(weeks.values())

COMMUNITY = {
    "COMS W3157": [
        {"url": "https://www.reddit.com/r/columbia/comments/gos4p9/",
         "summary": "Students in this older thread describe programming labs as a major time commitment.",
         "kind": "anecdote"},
        {"url": "https://www.reddit.com/r/columbia/comments/1vzxrht/coms_w3157_advanced_programming_jae_lee_or_brian/",
         "summary": "A small instructor discussion describes the course as demanding.",
         "kind": "anecdote"},
    ],
    "COMS W4170": [
        {"url": "https://www.reddit.com/r/columbia/comments/162zpcq/", "instructor": "Lydia Chilton",
         "summary": "A 2023 student thread describes a group web-application project and a heavier workload near its deadline.",
         "kind": "anecdote"},
    ],
}


def forum_notes(section):
    return [note for note in COMMUNITY.get(section.course_id, [])
            if not note.get("instructor") or same_instructor(section.instructor, note["instructor"])]


def community_evidence(sections):
    entries = {(s.course_id, entry["url"]): {"course": s.course_id, **entry}
               for s in sections for entry in forum_notes(s)}
    return [entries[key] for key in sorted(entries)]


def course_level(course_id):
    match = re.fullmatch(r"[A-Z]{2,5}\s+[A-Z]{1,2}([1-9])[0-9]{3}", course_id)
    return int(match[1]) * 1000 if match else None


def estimated_workload_fit(candidate, contexts, preference):
    """Estimate a preference fit using course levels only for unrated courses."""
    if not preference:
        return None, []
    reviews = {group.section_id: [review.heavy for review in group.reviews if review.heavy is not None]
               for group in contexts}
    academic = {s.course_id: s for s in candidate.sections if s.credits}
    signals = []
    estimated = []
    for course, section in academic.items():
        ratings = reviews.get(section.id)
        level = course_level(course)
        if ratings:
            signals.append(sum(ratings) / len(ratings))
        elif level:
            signals.append(LEVEL_INTENSITY[level // 1000 - 1])
            estimated.append(f"{course} ({level}-level)")
        else:
            return None, []
    if not estimated:
        return None, []
    intensity = sum(signals) / len(signals)
    if preference == "challenging":
        fit = min(1.0, intensity / .5)
    else:
        cap = .25 if preference == "light" else .5
        fit = 1.0 - max(0.0, intensity - cap) / (1.0 - cap)
    return fit, [
        f"Estimated {preference} workload fit: {fit:.0%}. Course numbers were used for {', '.join(estimated)}. "
        "Course level is a planning heuristic. Workload can vary by instructor and section."
    ]


def assess_workload(candidate, contexts, preference, workload_target=None):
    if not preference and workload_target is None:
        return None, []
    reviews_by_section = {group.section_id: group.reviews for group in contexts}
    academic = {section.course_id: section for section in candidate.sections if section.credits}
    total = len(academic)
    if not total:
        return None, []
    known_workload = []
    for section in academic.values():
        ratings = [review.heavy for review in reviews_by_section.get(section.id, []) if review.heavy is not None]
        if ratings:
            known_workload.append(sum(ratings) / len(ratings))

    rationale = []
    workload = None
    observed = len(known_workload)
    heavy = sum(known_workload)
    if preference:
        low, high = heavy / total, (heavy + total - observed) / total
        if preference == "challenging":
            if low >= .5:
                workload = 1.0
            elif high < .5:
                workload = high / .5
        else:
            cap = .25 if preference == "light" else .5
            if high <= cap:
                workload = 1.0
            elif low > cap:
                workload = max(0.0, 1 - (low - cap) / (1 - cap))
        rationale.append(
            f"{preference.title()} workload: exact CULPA workload evidence covers {observed}/{total} courses. "
            f"Estimated heavy share ranges from {low:.0%} to {high:.0%}. "
            + ("Fit is unavailable within that evidence range." if workload is None else f"Fit is {workload:.0%}.")
        )
    elif observed == total:
        workload = max(0.0, 1 - abs(heavy - workload_target) / total)
    return workload, rationale
