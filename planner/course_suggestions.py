from collections import Counter
from statistics import mean

from .course_load import load_guidance
from .preference_evidence import same_instructor
from .programs import computer_science_subject
from .schema import Candidate, CourseSuggestion
from .workflow import eligible_sections, linked_bundle


def fitting_sections(workflow, inputs, snapshot, schedule, *, cs_only=False):
    """Find individual additions while keeping every saved meeting fixed."""
    profile = inputs.profile
    policy = load_guidance(profile.major)
    cap = min(profile.max_credits, policy["regular_max"]) if policy else profile.max_credits
    remaining = cap - schedule.credits
    if remaining <= 0 or any(not section.meetings for section in schedule.sections):
        return []

    fixed = [meeting for section in schedule.sections for meeting in section.meetings]
    existing = {section.course_id for section in schedule.sections}
    request = inputs.model_copy(update={
        "profile": profile.model_copy(update={"min_credits": 0, "max_credits": remaining, "course_count": None}),
        "busy_blocks": [*inputs.busy_blocks, *fixed],
    })
    available = {section.id for section in eligible_sections(snapshot.sections, request)}
    suggestions = []
    for group in workflow.preferences.order(inputs, snapshot):
        code = group[0].course_id
        if code in existing or (cs_only and not computer_science_subject(code.split()[0])):
            continue
        by_id = {section.id: section for section in group}
        for section in sorted(group, key=lambda row: not any(
            same_instructor(row.instructor, instructor) for instructor in profile.preferred_instructors
        )):
            if not section.credits or section.id not in available:
                continue
            sections = [section, *(item for item in linked_bundle(section, by_id) if item.id != section.id)]
            if any(item.id not in available for item in sections):
                continue
            candidate = Candidate(id=section.id, sections=sections, credits=sum(item.credits for item in sections))
            if not workflow.validator.errors(candidate, request, snapshot.model_copy(update={"sections": sections})):
                suggestions.append(sections)
                break
        if len(suggestions) == 3:
            break
    return suggestions


def suggestion_card(sections, reviews, *, recommend_instructor=False):
    lecture = sections[0]
    matched = [review for review in reviews if lecture.instructor and review.section_id == lecture.id
               and (not review.provider_course_code or review.provider_course_code == lecture.course_id)
               and (not review.provider_instructor_name or same_instructor(lecture.instructor, review.provider_instructor_name))]
    if not matched:
        return CourseSuggestion(sections=sections)

    ratings = [review.fit * 5 for review in matched if review.fit is not None]
    styles = Counter(style for review in matched for style in set(review.teaching_styles))
    loads = [review.heavy for review in matched if review.heavy is not None]
    count = len(matched)
    count_label = f"{count} matched student review" + ("s" if count != 1 else "")
    average = mean(ratings) if ratings else None
    if len(ratings) == count:
        lines = [f"{average:.1f}/5 from {count_label}."]
    elif ratings:
        lines = [f"{average:.1f}/5 from {len(ratings)} rated reviews ({count_label} total)."]
    else:
        lines = [f"{count_label.capitalize()}."]
    if styles:
        labels = {"structured": "structured instruction"}
        top = sorted(styles, key=lambda style: (-styles[style], style))[:3]
        lines.append("Reported teaching style includes " + ", ".join(labels.get(style, style) for style in top) + ".")
    if loads:
        load = {frozenset({True}): "demanding", frozenset({False}): "manageable"}.get(frozenset(loads))
        if len(loads) == 1:
            lines.append(f"One review describes the workload as {load}.")
        elif load:
            lines.append(f"{len(loads)} reviews describe the workload as {load}.")
        else:
            lines.append("Students report mixed experiences with workload.")
    if quotes := list(dict.fromkeys(review.summary for review in matched if review.summary)):
        # A short attributed excerpt provides context when no rating or teaching style was reported.
        if not styles:
            end = "" if quotes[0].endswith((".", "?", "!")) else "…"
            lines.append(f"One student wrote: “{quotes[0]}{end}”")
    if recommend_instructor:
        if len(ratings) >= 2 and average >= 4:
            lines.append("I’d put this section on your shortlist based on the ratings. Use the workload reports to decide whether it fits your semester.")
        elif len(ratings) >= 2 and average >= 3.5:
            lines.append("I’d consider this section and compare it with the other instructors available to you.")
        elif len(ratings) >= 2:
            lines.append("I’d compare other sections before choosing this one, given the ratings above.")
        else:
            lines.append("I’d treat these reviews as a starting point. There’s too little rating evidence for a firm recommendation.")
    return CourseSuggestion(sections=sections, review_summary=" ".join(lines), review_source=matched[0].source)
