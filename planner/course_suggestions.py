from statistics import mean

from .course_load import load_guidance
from .preference_evidence import interest_evidence, matches_interest, phrase, same_instructor
from .programs import computer_science_subject, completed_course_codes, major_course_codes
from .review_summary import summarize_reviews
from .schema import Candidate, CourseSuggestion
from .workflow import allowed_times, automatic_alternatives, eligible_sections, linked_bundle, requirement_assignment, section_excluded


DEPARTMENT_ALIASES = {
    "econ": "ECON", "economics": "ECON", "math": "MATH", "mathematics": "MATH", "stats": "STAT", "statistics": "STAT",
    "psych": "PSYC", "psychology": "PSYC", "political science": "POLS", "mechanical engineering": "MECE",
    "biology": "BIOL", "chemistry": "CHEM", "physics": "PHYS", "history": "HIST", "philosophy": "PHIL",
}


def suggestion_credit_cap(profile):
    policy = load_guidance(profile.major)
    return min(profile.max_credits, policy["regular_max"]) if policy else profile.max_credits


def fitting_sections(workflow, inputs, snapshot, schedule, *, cs_only=False, humanities=False,
                     query="", one_section_per_course=False, limit=3, replacing=None):
    """Find individual additions while keeping the supplied meetings fixed."""
    profile = inputs.profile
    remaining = suggestion_credit_cap(profile) - schedule.credits
    if remaining <= 0 or any(not section.meetings for section in schedule.sections):
        return []

    fixed = [meeting for section in schedule.sections for meeting in section.meetings]
    existing = {section.course_id for section in schedule.sections}
    unavailable_courses = completed_course_codes([*existing, *([replacing] if replacing else [])])
    request = inputs.model_copy(update={
        "profile": profile.model_copy(update={
            "min_credits": max(0, profile.min_credits - schedule.credits) if replacing else 0,
            "max_credits": remaining, "course_count": None,
        }),
        "busy_blocks": [*inputs.busy_blocks, *fixed],
    })
    topic = phrase(query)
    department = DEPARTMENT_ALIASES.get(topic)
    if not department and topic and any(section.course_id.partition(" ")[0] == topic.upper()
                                       for section in snapshot.sections):
        department = topic.upper()
    pool = snapshot.sections
    if department:
        pool = [section for section in pool if section.course_id.partition(" ")[0] == department]
    eligible = eligible_sections(pool, request)
    available = {section.id for section in eligible}
    covered = existing | completed_course_codes(profile.completed_courses)
    redundant = set().union(*(choices - set(profile.preferred_courses)
                              for choices in automatic_alternatives(profile.major, snapshot.requirements)
                              if choices & covered))
    words = query.casefold().split() if not department else []
    compact = "".join(words)
    suggestions = []
    interest_option = None
    for group in workflow.preferences.order(inputs, snapshot, planned=sorted(existing), section_pool=eligible):
        code = group[0].course_id
        if humanities and not code.startswith(("HUMA ", "COCI ", "CL", "PHIL ", "ENGL ", "HIST ", "MUSI ", "AH")):
            continue
        if code in unavailable_courses or (not words and code in redundant) or (cs_only and not computer_science_subject(code.split()[0])):
            continue
        if len(suggestions) == limit and not any(matches_interest(section, interest)
                                              for section in group for interest in profile.interests):
            continue
        by_id = {section.id: section for section in group}
        for section in sorted(group, key=lambda row: not any(
            same_instructor(row.instructor, instructor) for instructor in profile.preferred_instructors
        )):
            if not section.credits or section.id not in available:
                continue
            if words:
                searchable = " ".join((section.course_id, section.title, section.instructor or "")).casefold()
                if not (compact in section.course_id.casefold().replace(" ", "") or all(word in searchable for word in words)
                        or matches_interest(section, query)):
                    continue
            sections = [section, *(item for item in linked_bundle(section, by_id) if item.id != section.id)]
            if any(item.id not in available for item in sections):
                continue
            candidate = Candidate(id=section.id, sections=sections, credits=sum(item.credits for item in sections))
            if not workflow.validator.errors(candidate, request, snapshot.model_copy(update={"sections": sections})):
                if len(suggestions) < limit:
                    suggestions.append(sections)
                if interest_option is None and any(matches_interest(section, interest) for interest in profile.interests):
                    interest_option = sections
                if (not words and not department) or one_section_per_course or len(suggestions) >= limit:
                    break
        if len(suggestions) == limit and (words or department or interest_option or not profile.interests):
            break
    if interest_option and interest_option not in suggestions:
        suggestions[-1] = interest_option
    return suggestions


def cs_watchlist(workflow, inputs, snapshot, schedule, *, replacing=None, limit=2):
    """Explain why published CS options missed the verified shortlist."""
    profile = inputs.profile
    cap = suggestion_credit_cap(profile)
    completed = completed_course_codes(profile.completed_courses)
    existing = {section.course_id for section in schedule.sections}
    excluded = completed_course_codes([*existing, *completed, *([replacing] if replacing else [])])
    watchlist = []
    for group in workflow.preferences.order(inputs, snapshot, planned=sorted(existing)):
        code = group[0].course_id
        if code in excluded or not computer_science_subject(code.split()[0]):
            continue
        choices = []
        for section in group:
            if not section.credits or section_excluded(section, profile) or (
                code[-4:].isdigit() and int(code[-4:]) >= 5000 and code not in profile.preferred_courses
            ):
                continue
            reasons = []
            if section.prerequisites is None:
                reasons.append((3, "prerequisites need verification"))
            elif section.prerequisites and not any(set(option) <= completed for option in section.prerequisites):
                missing = min((sorted(set(option) - completed) for option in section.prerequisites), key=len)
                reasons.append((4, "saved history is missing " + " and ".join(missing)))
            if schedule.credits + section.credits > cap:
                reasons.append((2, f"would bring your plan to {schedule.credits + section.credits:g} credits against a {cap:g}-credit cap"))
            if section.status != "open":
                reasons.append((1, "published section is closed" if section.status == "closed" else "seat availability is unconfirmed"))
            if not section.meetings:
                reasons.append((1, "meeting times are unpublished"))
            else:
                conflict = next((s for s in schedule.sections if any(
                    a.overlaps(b) for a in section.meetings for b in s.meetings or ()
                )), None)
                if conflict:
                    reasons.append((2, f"overlaps {conflict.course_id} in your plan"))
                elif any(not allowed_times(meeting, profile) or any(
                    meeting.overlaps(block) for block in inputs.busy_blocks
                ) for meeting in section.meetings):
                    reasons.append((2, "conflicts with your availability"))
            if reasons:
                choices.append((sum(weight for weight, _ in reasons), section, ", ".join(reason for _, reason in reasons)))
        if choices:
            _, section, reason = min(choices, key=lambda item: item[0])
            watchlist.append((section, reason))
        if len(watchlist) == limit:
            break
    return watchlist


def suggestion_card(sections, reviews, *, recommend_instructor=False):
    lecture = sections[0]
    matched = [review for review in reviews if lecture.instructor and review.section_id == lecture.id
               and (not review.provider_course_code or review.provider_course_code == lecture.course_id)
               and (not review.provider_instructor_name or same_instructor(lecture.instructor, review.provider_instructor_name))]
    if not matched:
        return CourseSuggestion(sections=sections)

    ratings = [review.fit * 5 for review in matched if review.fit is not None]
    count = len(matched)
    count_label = f"{count} matched student review" + ("s" if count != 1 else "")
    average = mean(ratings) if ratings else None
    if len(ratings) == count:
        lines = [f"{average:.1f}/5 from {count_label}."]
    elif ratings:
        lines = [f"{average:.1f}/5 from {len(ratings)} rated reviews ({count_label} total)."]
    else:
        lines = [f"{count_label.capitalize()}."]
    lines.append(summarize_reviews(matched))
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

def addition_reason(section, inputs, snapshot, schedule):
    completed = completed_course_codes(inputs.profile.completed_courses)
    planned = [item.course_id for item in schedule.sections if item.credits]
    assigned = requirement_assignment(snapshot.requirements, completed, [*planned, section.course_id])
    rules = [snapshot.requirements[index].source.title for (index, _), code in assigned.items()
             if code == section.course_id]
    reasons = [f"Can advance {rules[0]}."] if rules else []
    if not rules and section.course_id in major_course_codes(inputs.profile.major, [section], snapshot.requirements):
        reasons.append("In your major’s subject area. Confirm elective credit in Stellic.")
    interest = next((item for item in inputs.profile.interests if matches_interest(section, item)), None)
    if interest:
        evidence = interest_evidence(section, interest)
        reasons.append({
            "course title": f"The course title matches your interest in {interest}.",
            "catalog topics": f"The catalog covers topics related to {interest}.",
            "subject area": f"This course is in the subject area for {interest}.",
        }[evidence])
    if section.enrolled is not None and section.capacity:
        reasons.append(f"Published enrollment was {section.enrolled} of {section.capacity}.")
    fallback = ("Fits your current timetable and credit limit." if schedule.sections
                else "Fits your saved course history, time preferences, and credit limit.")
    return " ".join(reasons) or fallback
