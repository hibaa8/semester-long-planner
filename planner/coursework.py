"""Evidence for student preferences about the work a course requires."""

import re
from functools import lru_cache

from .preference_evidence import same_instructor
from .schema import Citation

WORKFLOW_LABELS = {
    "projects": "projects", "labs": "labs and programming assignments",
    "problem_sets": "problem sets", "exams": "exams", "writing": "papers and essays",
    "discussion": "discussions and presentations",
}
WORKFLOW_PATTERNS = {
    "projects": r"\b(?:projects? (?:are|is|will be) required|final project|team projects?|group projects?|design projects?|programming projects?|project[- ]based|course project)\b",
    "labs": r"\b(?:weekly labs?|lab assignments?|programming labs?|coding assignments?|programming assignments?|\d+ labs?|lab \d+)\b",
    "problem_sets": r"\b(?:weekly homework|problem sets?|psets)\b",
    "exams": r"\b(?:midterms?|exams?|in-class tests?)\b",
    "writing": r"\b(?:research papers?|term papers?|essays?|writing assignments?)\b",
    "discussion": r"\b(?:class discussions?|discussion[- ]based|student presentations?|seminar presentations?)\b",
}
COMMUNITY = {
    "COMS W3157": [
        {"url": "https://www.reddit.com/r/columbia/comments/gos4p9/",
         "summary": "Students in this older thread describe programming labs as a major time commitment.",
         "kind": "anecdote", "coursework": ["labs"]},
        {"url": "https://www.reddit.com/r/columbia/comments/1vzxrht/coms_w3157_advanced_programming_jae_lee_or_brian/",
         "summary": "A small instructor discussion describes the course as demanding.",
         "kind": "anecdote", "coursework": []},
    ],
    "COMS W4170": [
        {"url": "https://www.reddit.com/r/columbia/comments/162zpcq/", "instructor": "Lydia Chilton",
         "summary": "A 2023 student thread describes a group web-application project and a heavier workload near its deadline.",
         "kind": "anecdote", "coursework": ["projects"]},
    ],
}


@lru_cache(maxsize=4096)
def coursework_formats(text):
    formats = set()
    for clause in re.split(r"[.!?;]|\b(?:but|however)\b", text.casefold()):
        if re.search(r"\b(?:no|not|never|without|rarely|optional|prerequisites?)\b", clause):
            continue
        formats.update(key for key, pattern in WORKFLOW_PATTERNS.items() if re.search(pattern, clause))
    return frozenset(formats)


def forum_notes(section):
    return [note for note in COMMUNITY.get(section.course_id, [])
            if not note.get("instructor") or same_instructor(section.instructor, note["instructor"])]


def community_evidence(sections):
    entries = {(s.course_id, entry["url"]): {"course": s.course_id, **entry}
               for s in sections for entry in forum_notes(s)}
    return [entries[key] for key in sorted(entries)]


def coursework_evidence(section, reviews=()):
    formats = coursework_formats(section.description)
    return {
        "catalog": formats,
        "culpa": frozenset(tag for review in reviews for tag in (
            set(review.coursework) | coursework_formats(review.summary) | coursework_formats(review.workload or "")
        )),
        "community": frozenset(tag for note in forum_notes(section) for tag in note["coursework"]),
    }


def assess_coursework(candidate, contexts, profile, workload_target=None):
    reviews_by_section = {group.section_id: group.reviews for group in contexts}
    academic = {section.course_id: section for section in candidate.sections if section.credits}
    total = len(academic)
    style = profile.preferred_workflow
    known_workload, matched, described = [], [], 0
    sources = {}
    for section in academic.values():
        reviews = reviews_by_section.get(section.id, [])
        if style:
            evidence = coursework_evidence(section, reviews)
            described += bool(evidence["catalog"] or evidence["culpa"])
            confirmed = style in evidence["catalog"] or style in evidence["culpa"]
            # Course-level forum posts corroborate format. They carry no score by themselves.
            if confirmed:
                origin = [name for name in ("catalog", "culpa", "community") if style in evidence[name]]
                matched.append(f"{section.course_id} ({', '.join(origin)})")
            if style in evidence["community"]:
                for note in forum_notes(section):
                    if style in note["coursework"]:
                        sources[note["url"]] = Citation(id=note["url"], kind="review",
                                                        title=f"Community report · {section.course_id}", url=note["url"])
        ratings = [review.heavy for review in reviews if review.heavy is not None]
        if ratings:
            known_workload.append(sum(ratings) / len(ratings))

    rationale = []
    workflow = workload = None
    if total and style:
        if matched or described == total:
            workflow = len(matched) / total
        rationale.append(
            f"Preferred coursework: {WORKFLOW_LABELS[style]}. Supported in {len(matched)}/{total} courses"
            + (f": {', '.join(matched)}." if matched else ".")
            + f" Catalog or exact review format evidence covers {described}/{total} courses."
        )
        if sources and not matched:
            rationale.append("Forum evidence is anecdotal and does not confirm the format for this section.")
    preference = profile.preferred_workload
    if total and (preference or workload_target is not None):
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
    return workflow, workload, rationale, list(sources.values())
