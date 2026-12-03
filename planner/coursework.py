"""Course workload evidence from matched reviews and public discussion."""

from .preference_evidence import same_instructor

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
