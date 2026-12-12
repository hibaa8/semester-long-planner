from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from itertools import combinations
from time import monotonic
from uuid import uuid4
from zoneinfo import ZoneInfo

from .major_registry import APPLIED_MATH_MS, MAJORS, resolve_major
from .tracing import span
from .course_load import count_courses, load_guidance, minimum_recommended_courses, recommendation_counts
from .coursework import (COURSE_LEVEL_GUIDE, assess_workload, course_level, estimated_workload_fit,
                         peak_weekly_class_hours, published_coursework, reported_weekly_hours)
from .preference_evidence import (DIRECT_INTEREST_MATCH, interest_evidence, interest_program, matches_interest,
                                  review_supports_style, same_instructor)
from .programs import (APMA_CODE, MODELED_PROGRAMS, applied_math_bs_technical_codes, applied_math_ms_section, CORE_PREREQUISITES, CS_BA_EQUIVALENTS, CS_EQUIVALENTS, COURSE_ALIASES, major_course_codes,
                       computer_science_subject, completed_course_codes, cs_physics_sequence_matches,
                       engineering_cs_year_courses, needs_college_seminar_permission, requirement_priority, sequence_courses)
from .schema import (
    Blocked, Candidate, Citation, PlanInput, Rejection, ReviewContext, ScheduleResult,
    ScoredCandidate, Section, TermSnapshot,
)

NEW_YORK = ZoneInfo("America/New_York")
SCORING_VERSION = "columbia-rubric-v21"
QUANTITATIVE_DEPARTMENTS = {"MATH", "STAT", "APMA"}
CS_RELATED_DEPARTMENTS = {"ELEN", "ENGI", "IEOR", "ORCA", "ORCS", "APMA", "MATH", "STAT"}

# Columbia's Spring 2027 Directory identifies these lectures as having required
# discussions. The section feed can list the two components without linking them.
SPRING_2027_POLITICAL_SCIENCE_DISCUSSIONS = {
    "POLS UN3100", "POLS UN3173", "POLS GU4134", "POLS GU4280", "POLS GU4712", "POLS GU4722",
}


def required_discussion_unverified(section, term):
    return (
        term == "2027-spring"
        and section.credits > 0
        and section.course_id in SPRING_2027_POLITICAL_SCIENCE_DISCUSSIONS
        and not section.linked_section_ids
    )


def major_adjacent(code):
    subject = code.split()[0]
    return subject in CS_RELATED_DEPARTMENTS or computer_science_subject(subject)


def cs_degree_related(profile, sections, requirements, major_courses, *, credited=None):
    """Identify CS work and specifically relevant ways to fill open schedule slots."""
    if not profile.major.endswith(("-CS-BS", "-CS-BA")):
        return set()
    named = ({code for code, priority in credited.items() if priority >= 2} if credited is not None else
             {course for rule in requirements if requirement_priority(rule) >= 2 for course in rule.courses})
    technical = {code for rule in requirements if rule.source.id == "seas-cs-technical-electives"
                 for code in rule.courses if major_adjacent(code)}
    return major_courses | named | technical | {
        section.course_id for section in sections
        if any(matches_interest(section, interest) for interest in profile.interests)
    }


def is_unrequested_quantitative(section, profile):
    return (
        section.course_id.split()[0] in QUANTITATIVE_DEPARTMENTS
        and section.course_id.replace(" ", "") not in {code.upper().replace(" ", "") for code in profile.preferred_courses}
        and not any(matches_interest(section, interest) for interest in profile.interests)
    )



def allowed_times(interval, profile):
    start, end = interval.start.astimezone(NEW_YORK), interval.end.astimezone(NEW_YORK)
    return (
        start.weekday() not in profile.avoid_weekdays
        and (profile.earliest_start is None or start.time() >= profile.earliest_start.replace(tzinfo=None))
        and (profile.latest_end is None or end.time() <= profile.latest_end.replace(tzinfo=None))
    )


def section_excluded(section, profile):
    return (any(section.course_id.upper().replace(" ", "") == code.upper().replace(" ", "")
                for code in profile.excluded_courses)
            or any(same_instructor(section.instructor, name) for name in profile.excluded_instructors))


def eligible_sections(sections, request, *, calendar_exempt=()):
    profile = request.profile
    completed = completed_course_codes(profile.completed_courses)
    preferred = {" ".join(code.upper().split()) for code in profile.preferred_courses}
    return [
        section for section in sections
        if section.course_id not in completed and section.status == "open"
        and (applied_math_ms_section(section) if profile.major == APPLIED_MATH_MS else
             not section.course_id[-4:].isdigit() or int(section.course_id[-4:]) < 5000 or section.course_id in preferred)
        and not section_excluded(section, profile)
        and section.meetings and section.prerequisites is not None
        and (not section.prerequisites or any(set(option) <= completed for option in section.prerequisites))
        and not needs_college_seminar_permission(section.course_id)
        and not required_discussion_unverified(section, request.term)
        and (not profile.major.startswith("CC-") or set(CORE_PREREQUISITES.get(section.course_id, ())) <= completed)
        and (profile.major != "SEAS-CS-BS" or cs_physics_sequence_matches(section.course_id, completed))
        and all(allowed_times(meeting, profile) for meeting in section.meetings)
        and (section.id in calendar_exempt or not any(
            meeting.overlaps(block) for meeting in section.meetings for block in request.busy_blocks
        ))
    ]




def planning_minor(profile):
    if not profile.minor or profile.year not in (3, 4) or not profile.major.endswith(("-BA", "-BS")):
        return None
    school = profile.major.split("-", 1)[0]
    return None if resolve_major(school, profile.minor) == profile.major else profile.minor


def preference_courses(sections, preference):
    """Use direct department matches for named disciplines when available."""
    program = interest_program(preference)
    sections = tuple(sections)
    direct = {section.course_id for section in sections
              if section.credits and program and section.course_id.split()[0] in program.subjects}
    return direct or {section.course_id for section in sections
                      if section.credits and matches_interest(section, preference)}


def interest_fit_notes(request, snapshot, candidate, alternatives):
    eligible = eligible_sections(snapshot.sections, request)
    planned = {section.course_id for section in candidate.sections if section.credits}
    alternate = {section.course_id for item in alternatives for section in item.candidate.sections if section.credits}
    completed = completed_course_codes(request.profile.completed_courses)
    notes = []
    for interest in request.profile.interests:
        program = interest_program(interest)
        matches = preference_courses(snapshot.sections, interest)
        if planned & matches:
            continue
        if alternate & matches:
            codes = ", ".join(sorted(alternate & matches)[:3])
            notes.append(f"Other valid schedules include {codes} for your interest in {interest}.")
            continue
        if any(section.course_id in matches for section in eligible):
            notes.append(f"Some sections related to {interest} were individually eligible. The search found no fit "
                         "in the recommended schedule given degree progress and schedule conflicts.")
            continue
        if not program:
            notes.append(f"No verified course match for {interest} made this schedule.")
            continue
        reasons = set()
        for section in snapshot.sections:
            if section.course_id not in matches:
                continue
            if section.course_id in completed:
                reasons.add("already completed")
            elif section.status != "open":
                reasons.add("closed or unconfirmed")
            elif needs_college_seminar_permission(section.course_id):
                reasons.add("instructor permission required")
            elif required_discussion_unverified(section, request.term):
                reasons.add("required discussion details unverified")
            elif section.prerequisites is None:
                reasons.add("enrollment or prerequisite details unverified")
            elif section.prerequisites and not any(set(option) <= completed for option in section.prerequisites):
                reasons.add("prerequisites unmet")
            else:
                reasons.add("time or other planning constraints")
        detail = f" The catalog showed sections with these limits: {', '.join(sorted(reasons))}." if reasons else ""
        notes.append(f"No eligible {program.name} section was verified for this term.{detail}")
    return notes


def automatic_alternatives(major, requirements):
    # A student may explicitly request another course in these slots, but
    # automatically filling a term with substitutes rarely advances the degree.
    if major.endswith(("-CS-BS", "-CS-BA")):
        restrictions = CS_EQUIVALENTS if major == "SEAS-CS-BS" else CS_BA_EQUIVALENTS
        return (*restrictions, *(set(rule.courses) for rule in requirements
                                if "-cs-math-" in rule.source.id or rule.source.id.startswith("seas-core-cs-science-")))
    if major == "SEAS-MECE-BS":
        return tuple(set(rule.courses) for rule in requirements if rule.source.id.startswith("seas-mece-choice-"))
    if major.endswith("-PSYC-BA"):
        return tuple(set(rule.courses) for rule in requirements if rule.source.id.endswith("-stats"))
    return ()


@dataclass(frozen=True)
class RevisionFocus:
    courses: tuple[str, ...] = ()
    interests: tuple[str, ...] = ()
    instructors: tuple[str, ...] = ()
    styles: tuple[str, ...] = ()
    workload: str | None = None
    min_departments: int | None = None
    excluded_candidate: str | None = None
    locked_sections: frozenset[str] | None = None
    require_cs_change: bool = False

    def keeps_sections(self, candidate):
        return self.locked_sections is None or self.locked_sections <= {s.id for s in candidate.sections}

    def accepts_additions(self, sections):
        return not self.require_cs_change or any(
            s.credits and s.id not in (self.locked_sections or ()) and computer_science_subject(s.course_id.split()[0])
            for s in sections
        )

    def section_priority(self, section):
        code = section.course_id.upper().replace(" ", "")
        return sum(code == value.upper().replace(" ", "") for value in self.courses) + sum(
            bool(matches_interest(section, value)) for value in self.interests
        ) + sum(same_instructor(section.instructor, value) for value in self.instructors)

    def missing(self, candidate, contexts):
        sections = candidate.sections
        codes = {s.course_id.upper().replace(" ", "") for s in sections}
        workload, _ = assess_workload(candidate, contexts, self.workload)
        if workload is None:
            workload, _ = estimated_workload_fit(candidate, contexts, self.workload)
        return [
            *(f"course {value}" for value in self.courses if value.upper().replace(" ", "") not in codes),
            *(f"subject {value}" for value in self.interests if not any(matches_interest(s, value) for s in sections)),
            *(f"professor {value}" for value in self.instructors if not any(same_instructor(s.instructor, value) for s in sections)),
            *(f"review evidence for {value}" for value in self.styles
              if not any(review_supports_style(review, value) for item in contexts for review in item.reviews)),
            *(["requested workload fit"] if self.workload and workload != 1.0 else []),
            *(["more subject areas"] if self.min_departments and
              len({section.course_id.split()[0] for section in sections if section.credits}) < self.min_departments else []),
            *(["a different schedule"] if candidate.id == self.excluded_candidate else []),
        ]


CC_DISTRIBUTION = {"cc-core-global", "cc-core-science-b", "cc-core-science-c"}


def requirement_assignment(requirements, completed, planned=()):
    """Allow published College distribution overlaps while keeping other slots distinct."""
    core = [index for index, rule in enumerate(requirements) if rule.source.id in CC_DISTRIBUTION]
    if not core:
        return _assign_requirements(requirements, completed, planned)
    core_indices = set(core)
    major = [index for index in range(len(requirements)) if index not in core_indices]
    planned = tuple(planned)
    return {(indices[index], slot): course for indices in (major, core)
            for (index, slot), course in _assign_requirements(
                [requirements[i] for i in indices], completed, planned).items()}


def _assign_requirements(requirements, completed, planned):
    choices = defaultdict(list)
    for rule_index, rule in enumerate(requirements):
        for slot in range(rule.count):
            for course in rule.courses:
                choices[course].append((rule_index, slot))
    for aliases in COURSE_ALIASES:
        slots = sorted({slot for code in aliases for slot in choices[code]})
        for code in aliases:
            choices[code] = slots
    completed = set(completed)
    for aliases in COURSE_ALIASES:
        duplicates = sorted(completed & aliases)
        completed.difference_update(duplicates[1:])
    assignment = {}
    ids = [rule.source.id for rule in requirements]
    restrictions = (CS_EQUIVALENTS if any(key.startswith("seas-cs-") for key in ids) else
                    CS_BA_EQUIVALENTS if any(key.startswith(("cc-cs-", "gs-cs-")) for key in ids) else ())
    equivalents = set()

    def place(course, visited, allowed_slots):
        for slot in allowed_slots:
            if slot not in assignment and slot not in visited:
                assignment[slot] = course
                return True
        for slot in allowed_slots:
            if slot in visited:
                continue
            visited.add(slot)
            previous = assignment[slot]
            options = choices[previous] if previous != "MATH UN2015" else [
                option for option in choices[previous] if "-cs-math-" in requirements[option[0]].source.id
            ]
            if place(previous, visited, options):
                assignment[slot] = course
                return True
        return False

    prior = set(completed)
    order = sorted(prior, key=lambda value: (value != "MATH UN2015", len(choices[value]), value))
    order.extend(dict.fromkeys(course for course in planned if course not in prior))
    for course in order:
        groups = {index for index, codes in enumerate(restrictions) if course in codes}
        if groups & equivalents:
            continue
        options = choices[course]
        if course == "MATH UN2015":
            math_options = [option for option in options if "-cs-math-" in requirements[option[0]].source.id]
            if math_options:
                for option in math_options:
                    if place(course, set(), [option]):
                        equivalents.update(groups)
                continue
        if place(course, set(), options):
            equivalents.update(groups)
    return assignment


def course_requirement_priorities(requirements, completed, courses):
    priorities = {}
    for (index, _), course in requirement_assignment(requirements, completed, sorted(courses)).items():
        if course in courses:
            priorities[course] = max(priorities.get(course, 0), requirement_priority(requirements[index]))
    return priorities


class PreferencesAgent:
    def order(self, request: PlanInput, snapshot: TermSnapshot, *, planned=(), section_pool=None) -> list[list[Section]]:
        completed = completed_course_codes(request.profile.completed_courses)
        interests = set(request.profile.interests)
        preferred = {" ".join(code.upper().split()) for code in request.profile.preferred_courses}
        assigned = requirement_assignment(snapshot.requirements, completed, planned)
        needed = defaultdict(int)
        sequence = sequence_courses(request.profile, snapshot.requirements, request.term)
        cs_year = engineering_cs_year_courses(request.profile)
        major_courses = major_course_codes(request.profile.major, snapshot.sections, snapshot.requirements)
        technical = applied_math_bs_technical_codes(request.profile.major, snapshot.sections)
        redundant = set()
        if request.profile.major.endswith(("-CS-BS", "-CS-BA")):
            restrictions = CS_EQUIVALENTS if request.profile.major == "SEAS-CS-BS" else CS_BA_EQUIVALENTS
            redundant = set().union(*(codes for codes in restrictions if completed & codes))
        for index, rule in enumerate(snapshot.requirements):
            if sum(rule_index == index for rule_index, _ in assigned) >= rule.count:
                continue
            priority = requirement_priority(rule)
            for course in rule.courses:
                if course not in redundant:
                    needed[course] = max(needed[course], priority)
        unlocks = {
            next(iter(missing))
            for section in snapshot.sections
            if section.course_id not in completed and section.status == "open" and section.meetings
            and not needs_college_seminar_permission(section.course_id)
            and (section.course_id in preferred or any(matches_interest(section, interest) for interest in interests))
            for option in (section.prerequisites or [])
            if len(missing := set(option) - completed) == 1
        }
        senior_cs = request.profile.major == "SEAS-CS-BS" and request.profile.year >= 4
        groups = defaultdict(list)
        for section in snapshot.sections if section_pool is None else section_pool:
            groups[section.course_id].append(section)

        def key(group):
            course = group[0].course_id
            match = max((matches_interest(s, interest) for s in group for interest in interests), default=0)
            teacher = any(same_instructor(s.instructor, name) for s in group
                          for name in request.profile.preferred_instructors)
            possible = any(
                s.status == "open" and s.meetings is not None and s.prerequisites is not None
                and (not s.prerequisites or any(set(group) <= completed for group in s.prerequisites))
                for s in group
            )
            enrollment = max(
                (section.enrolled / section.capacity for section in group
                 if section.status == "open" and section.enrolled is not None and section.capacity),
                default=0,
            ) if course.startswith(("HUMA ", "COCI ", "AH")) else 0
            return (not possible, course in completed,
                    not (course in sequence and needed[course] >= (3 if snapshot.demo else 2)),
                    needed[course] != 4, needed[course] != 2, needed[course] != 3,
                    course not in cs_year or needed[course] < 2,
                    course not in preferred, snapshot.demo and not teacher,
                    request.profile.major == APMA_CODE and course not in major_courses,
                    course not in major_courses and (not match or snapshot.demo), -needed[course], not teacher,
                    course not in unlocks, -match, course not in major_courses, course not in technical,
                    request.profile.major == APMA_CODE and not major_adjacent(course),
                    senior_cs and not major_adjacent(course) and needed[course] == 1,
                    (course_level(course) or 5000) if request.profile.preferred_workload == "light" else 0,
                    -enrollment, course)

        return sorted(groups.values(), key=key)


def linked_bundle(section, by_id):
    members = {section.id}
    pending = [section]
    while pending:
        for linked in pending.pop().linked_section_ids:
            if linked in by_id and linked not in members:
                members.add(linked)
                pending.append(by_id[linked])
    return tuple(by_id[id_] for id_ in sorted(members))


class SchedulingAgent:
    def generate(self, groups, request: PlanInput, *, limit=10, previous=(), use_load_target=False,
                 requirements=(), focus=None):
        """Generate bounded hypotheses. The independent validator decides validity."""
        start = monotonic()
        examined = 0
        completed = completed_course_codes(request.profile.completed_courses)
        preferred = {" ".join(code.upper().split()) for code in request.profile.preferred_courses}
        alternatives = defaultdict(set)
        for choices in automatic_alternatives(request.profile.major, requirements):
            for code in choices - preferred:
                alternatives[code].update(choices - {code})
        preferred_order = {section.id for section in previous}
        groups = sorted(groups, key=lambda group: (
            -max(map(focus.section_priority, group)) if focus else 0,
            not any(s.id in preferred_order for s in group),
        ))
        bundles = []
        for group in groups:
            if use_load_target and completed & alternatives.get(group[0].course_id, set()):
                bundles.append([])
                continue
            by_id = {section.id: section for section in group}
            choices = {}
            for section in group:
                bundle = linked_bundle(section, by_id)
                # A zero-credit component cannot represent a course by itself.
                if sum(s.credits for s in bundle) > 0:
                    choices[tuple(s.id for s in bundle)] = bundle
            choices = sorted(choices.values(), key=lambda bundle: (
                any(s.status != "open" for s in bundle),
                -max(map(focus.section_priority, bundle)) if focus else 0,
                not any(s.id in preferred_order for s in bundle),
                not any(same_instructor(s.instructor, name) for s in bundle
                        for name in request.profile.preferred_instructors),
                tuple(s.id for s in bundle),
            ))
            bundles.append(choices)

        if focus and focus.locked_sections is not None:
            fixed = [s for s in previous if s.id in focus.locked_sections]
            current = {s.id: s for group in groups for s in group}
            if any(s.id not in current or (s.meetings, s.credits, s.instructor) != (
                current[s.id].meetings, current[s.id].credits, current[s.id].instructor
            ) for s in fixed):
                return [], False
            fixed = [current[s.id] for s in fixed]
            used = {s.course_id for s in fixed}
            needed = request.profile.course_count - count_courses(fixed)
            options = [()] if needed == 0 else (bundle for choices in bundles for bundle in choices)
            candidates = {}
            for bundle in options:
                if any(s.course_id in used for s in bundle):
                    continue
                if not focus.accepts_additions(bundle):
                    continue
                if use_load_target and any(alternatives.get(s.course_id, set()) & used for s in bundle):
                    continue
                if focus.courses and not set(focus.courses) <= used | {s.course_id for s in bundle}:
                    continue
                if any(a.overlaps(b) for s in fixed for a in s.meetings or () for t in bundle for b in t.meetings or ()):
                    continue
                sections = [*fixed, *bundle]
                ids = {s.id for s in sections}
                if any(s.status != "open" or not set(s.linked_section_ids) <= ids for s in sections):
                    continue
                credits = sum(s.credits for s in sections)
                if not request.profile.min_credits <= credits <= request.profile.max_credits:
                    continue
                key = "\n".join(sorted(s.id for s in sections))
                candidate = Candidate(id=sha256(key.encode()).hexdigest()[:20], sections=sections, credits=credits)
                candidates[candidate.id] = candidate
                if len(candidates) == limit:
                    break
            return list(candidates.values()), len(candidates) == limit

        limited = False
        guided = use_load_target or request.profile.course_count is not None
        memberships = defaultdict(list)
        for index, rule in enumerate(requirements):
            for course in rule.courses:
                memberships[course].append(index)
        exclusive = {course: indices[0] for course, indices in memberships.items()
                     if len(indices) == 1 and requirements[indices[0]].count == 1}
        group_slots = [exclusive.get(group[0].course_id) for group in groups]
        major_courses = major_course_codes(request.profile.major,
                                         (section for group in groups for section in group), requirements)
        technical = applied_math_bs_technical_codes(request.profile.major,
                                                    (section for group in groups for section in group))
        in_major = [group[0].course_id in major_courses for group in groups]
        major_suffix = [0] * (len(groups) + 1)
        for i in reversed(range(len(groups))):
            major_suffix[i] = major_suffix[i + 1] + bool(bundles[i] and in_major[i])

        group_credit_ranges = []
        for choices in bundles:
            totals = [sum(section.credits for section in bundle) for bundle in choices]
            group_credit_ranges.append((min(totals, default=0), max(totals, default=0)))

        @lru_cache(maxsize=1024)
        def remaining_credit_range(indices, remaining):
            lows, highs = zip(*(group_credit_ranges[i] for i in indices))
            return sum(sorted(lows)[:remaining]), sum(sorted(highs, reverse=True)[:remaining])

        def visit(indices, sections, credits, target, meetings, phase, minimum_major, major_count):
            nonlocal examined, limited
            examined += 1
            if examined > 20_000 or monotonic() - start > 0.5:
                limited = True
                return
            if phase and (examined > phase[0] or monotonic() > phase[1]):
                return
            major_needed = minimum_major - major_count
            if major_needed > 0 and (not indices or major_suffix[indices[0]] < major_needed):
                return
            if (major_count >= minimum_major and credits >= request.profile.min_credits
                    and (target is None or count_courses(sections) == target)):
                key = "\n".join(sorted(s.id for s in sections))
                yield Candidate(id=sha256(key.encode()).hexdigest()[:20],
                                sections=sections, credits=credits)
            if target is not None:
                remaining = target - count_courses(sections)
                if remaining <= 0 or len(indices) < remaining or major_needed > remaining:
                    return
                minimum, maximum = remaining_credit_range(indices, remaining)
                if (credits + minimum > request.profile.max_credits
                        or credits + maximum < request.profile.min_credits):
                    return
            used = {exclusive[s.course_id] for s in sections if s.course_id in exclusive}
            scheduled = {s.course_id for s in sections}
            choices = list(enumerate(indices))
            if focus and focus.min_departments:
                departments = {course.split()[0] for course in scheduled}
                choices.sort(key=lambda entry: (group_slots[entry[1]] in used,
                                                groups[entry[1]][0].course_id.split()[0] in departments))
            elif used:
                choices.sort(key=lambda entry: group_slots[entry[1]] in used)
            for position, i in choices:
                if limited or (phase and (examined > phase[0] or monotonic() > phase[1])):
                    return
                if major_suffix[i + 1] + in_major[i] < major_needed:
                    continue
                if target is not None and major_needed == remaining and not in_major[i]:
                    continue
                code = groups[i][0].course_id
                if use_load_target and alternatives.get(code, set()) & scheduled:
                    continue
                if use_load_target and any(code in alternatives.get(course, ()) for course in scheduled):
                    continue
                for bundle in bundles[i]:
                    total = credits + sum(s.credits for s in bundle)
                    if total > request.profile.max_credits or limited:
                        continue
                    next_meetings = [m for s in bundle for m in (s.meetings or [])] if guided else []
                    # Keep the targeted search focused on compatible partial combinations.
                    if any(a.overlaps(b) for a in next_meetings for b in meetings):
                        continue
                    yield from visit(indices[position + 1:], [*sections, *bundle], total, target,
                                     [*meetings, *next_meetings], phase, minimum_major, major_count + in_major[i])

        def proposals(target, indices, phase=None, minimum_major=0, anchors=None):
            first_courses = list(enumerate(indices)) if anchors is None else [(None, i) for i in anchors]
            roots = [(position, i, bundle) for position, i in first_courses for bundle in bundles[i]]
            if guided:
                # Give each course a first look before spending the budget on other sections of it.
                roots = [(position, i, bundles[i][option])
                         for option in range(max((len(bundles[i]) for _, i in first_courses), default=0))
                         for position, i in first_courses if option < len(bundles[i])]
            active = [
                visit(indices[position + 1:] if position is not None else tuple(j for j in indices if j != i),
                      list(bundle), sum(s.credits for s in bundle), target,
                      [m for s in bundle for m in (s.meetings or [])] if guided else [], phase,
                      minimum_major, in_major[i])
                for position, i, bundle in roots
                if sum(s.credits for s in bundle) <= request.profile.max_credits
            ]
            while active and not limited and (not phase or (examined <= phase[0] and monotonic() <= phase[1])):
                remaining = []
                for root in active:
                    if limited:
                        break
                    candidate = next(root, None)
                    if candidate is not None:
                        remaining.append(root)
                        yield candidate
                active = remaining

        policy = load_guidance(request.profile.major)
        target = request.profile.course_count
        all_indices = tuple(i for i, choices in enumerate(bundles) if choices)
        candidates = {}
        minor = planning_minor(request.profile) if not focus and not previous else None
        def try_anchors(indices, anchors, capacity, ceiling):
            stop_at = min(ceiling, len(candidates) + capacity)
            if len(candidates) >= stop_at:
                return
            mixes = {frozenset(s.course_id for s in candidate.sections) for candidate in candidates.values()}
            phase = (examined + 2_000, monotonic() + .045)
            for candidate in proposals(target, indices, phase, anchors=anchors):
                mix = frozenset(s.course_id for s in candidate.sections)
                if mix not in mixes:
                    candidates[candidate.id] = candidate
                    mixes.add(mix)
                if len(candidates) >= stop_at:
                    break

        if use_load_target and limit > 1:
            degree_courses = {course for rule in requirements if requirement_priority(rule) >= 2
                              for course in rule.courses}
            cs_related = cs_degree_related(request.profile, (group[0] for group in groups), requirements, major_courses)
            priority_courses = major_courses | degree_courses | technical | cs_related | preferred
            priority_indices = tuple(
                i for i in all_indices
                if groups[i][0].course_id in priority_courses
                or any(s.id in preferred_order
                       or any(same_instructor(s.instructor, name) for name in request.profile.preferred_instructors)
                       for s in groups[i])
            )
            if priority_indices and priority_indices != all_indices:
                # Reserve space and time for the full catalog if the focused pool cannot fill the term.
                phase = (examined + 2_000, monotonic() + (.10 if cs_related else .06))
                for candidate in proposals(target, priority_indices, phase):
                    candidates.setdefault(candidate.id, candidate)
                    if len(candidates) >= max(1, limit // (2 if cs_related else 3)):
                        break

            minor_indices = []
            if minor:
                possible_minor = preference_courses(
                    (section for i in all_indices for bundle in bundles[i] for section in bundle), minor
                )
                minor_indices = [i for i in all_indices if groups[i][0].course_id in possible_minor][:12]

            interests = request.profile.interests
            by_interest = [sorted((i for i in all_indices if max(matches_interest(s, interest) for s in groups[i])),
                                  key=lambda i: (-max(matches_interest(s, interest) for s in groups[i]), i))
                           for interest in interests]
            # Give each interest and its strongest cross-department match a chance to anchor a schedule.
            interest_courses = list(dict.fromkeys(
                i for rank in range(6) for matches in by_interest for i in matches[rank:rank + 1]))[:16]
            if interest_courses:
                interest_limit = max(len(candidates), limit - (2 if minor_indices else 0))
                # Explore both a degree-first term and combinations that cover several interests.
                pools = (
                    tuple(dict.fromkeys((*priority_indices, *interest_courses))),
                    tuple(dict.fromkeys((*interest_courses, *priority_indices))),
                    tuple(dict.fromkeys((*interest_courses, *all_indices))),
                )
                for pool in dict.fromkeys(pools):
                    try_anchors(pool, interest_courses, 2, interest_limit)

            if minor_indices:
                # Try one minor course alongside degree progress, including a mix with other interests.
                try_anchors(priority_indices, minor_indices, 1, limit)
                if interest_courses:
                    leading_interests = [matches[0] for matches in by_interest if matches]
                    combined = tuple(dict.fromkeys((*leading_interests, *priority_indices)))
                    try_anchors(combined, minor_indices, 1, limit)
                if all_indices != priority_indices:
                    try_anchors(all_indices, minor_indices, 1, limit)

            preferred_load = target or (policy["targets"][0] if policy and policy["targets"] else None)
            major_target = min(major_suffix[0], preferred_load or 4)
            major_goal = min(limit, max((limit + 1) // 2, len(candidates) + 2))
            for minimum_major in range(major_target, 0, -1):
                if len(candidates) >= major_goal:
                    break
                phase = (examined + 1_000, monotonic() + .025)
                # A feasible four-course plan can cover more of the major than a five-course plan.
                for candidate in proposals(target, all_indices, phase, minimum_major):
                    candidates.setdefault(candidate.id, candidate)
                    if len(candidates) >= major_goal:
                        break

            if request.profile.major.endswith(("-CS-BS", "-CS-BA")):
                # Explore schedules with a wider elective mix even when the
                # first viable combinations cluster in math and statistics.
                diverse_indices = tuple(i for i in all_indices
                                        if not is_unrequested_quantitative(groups[i][0], request.profile))
                if diverse_indices != all_indices and len(candidates) < limit:
                    initial_count = len(candidates)
                    phase = (examined + 2_000, monotonic() + .06)
                    for candidate in proposals(target, diverse_indices, phase):
                        candidates.setdefault(candidate.id, candidate)
                        if len(candidates) >= min(limit, initial_count + 2):
                            break

        if target:
            active = [proposals(target, all_indices)]
            if not candidates and all_indices:
                # A tight cap can require a low-credit course buried in the ranked pool.
                lowest_credit = min(group_credit_ranges[i][0] for i in all_indices)
                credit_anchors = [i for i in all_indices if group_credit_ranges[i][0] == lowest_credit]
                if len(credit_anchors) < len(all_indices):
                    active.insert(0, proposals(target, all_indices, anchors=credit_anchors))
        elif use_load_target and policy and policy["targets"]:
            # Produce a feasible lightweight candidate before spending the bounded
            # search on the school's preferred number of courses.
            active = [proposals(None, all_indices), proposals(policy["targets"][0], all_indices)]
        else:
            active = [proposals(None, all_indices)]

        # Give both the recommended load and lighter options a chance in the same run.
        while active and not limited and len(candidates) < limit:
            remaining = []
            for stream in active:
                candidate = next(stream, None)
                if candidate is None:
                    continue
                candidates.setdefault(candidate.id, candidate)
                remaining.append(stream)
                if len(candidates) == limit:
                    break
            active = remaining
        return list(candidates.values()), limited or len(candidates) == limit


class Validator:
    def current_section_errors(self, candidate, request, snapshot, *, calendar_exempt=()):
        current = {section.id: section for section in snapshot.sections}
        sections = []
        for saved in candidate.sections:
            offered = current.get(saved.id)
            if offered is None or offered.status != "open":
                return ["SECTION_NOT_OFFERED"]
            if (offered.course_id, offered.instructor, offered.credits, offered.meetings) != (
                saved.course_id, saved.instructor, saved.credits, saved.meetings
            ):
                return ["SECTION_CHANGED"]
            sections.append(offered)
        return self.errors(candidate.model_copy(update={"sections": sections}), request, snapshot, calendar_exempt=calendar_exempt)

    def errors(self, candidate: Candidate, request: PlanInput, snapshot: TermSnapshot, *, calendar_exempt=()) -> list[str]:
        if request.term != snapshot.term:
            return ["SECTION_NOT_OFFERED"]
        canonical = {section.id: section for section in snapshot.sections}
        if any(canonical.get(s.id) != s or s.status != "open" for s in candidate.sections):
            return ["SECTION_NOT_OFFERED"]
        completed = completed_course_codes(request.profile.completed_courses)
        codes = set()
        if request.profile.major == APPLIED_MATH_MS:
            if any(not applied_math_ms_section(section) for section in candidate.sections):
                codes.add("COURSE_OUTSIDE_PROGRAM")
            elif snapshot.requirements:
                finished = requirement_assignment(snapshot.requirements, completed)
                planned = requirement_assignment(snapshot.requirements, completed,
                                                 [section.course_id for section in candidate.sections if section.credits])
                if len(planned) - len(finished) < count_courses(candidate.sections):
                    codes.add("GRADUATE_REQUIREMENT_SLOTS_FILLED")
        if not candidate.sections or not request.profile.min_credits <= candidate.credits <= request.profile.max_credits:
            codes.add("CREDITS_OUT_OF_RANGE")
        if abs(sum(s.credits for s in candidate.sections) - candidate.credits) > 1e-8:
            codes.add("CREDITS_OUT_OF_RANGE")
        policy = load_guidance(request.profile.major)
        if policy and candidate.credits > policy["regular_max"]:
            codes.add("SCHOOL_CREDIT_LIMIT")
        if request.profile.course_count and count_courses(candidate.sections) != request.profile.course_count:
            codes.add("COURSE_COUNT_MISMATCH")
        credited_courses = [s.course_id for s in candidate.sections if s.credits]
        unique_courses = set(credited_courses)
        if len(credited_courses) != len(unique_courses) or any(len(unique_courses & group) > 1 for group in COURSE_ALIASES):
            codes.add("DUPLICATE_COURSE")
        if len({s.id for s in candidate.sections}) != len(candidate.sections):
            codes.add("DUPLICATE_SECTION")
        if any(s.course_id not in credited_courses for s in candidate.sections):
            codes.add("LINKED_SECTION_MISSING")
        section_ids = {s.id for s in candidate.sections}
        intervals = []
        for section in candidate.sections:
            if section_excluded(section, request.profile):
                codes.add("EXCLUDED_COURSE_OR_INSTRUCTOR")
            if needs_college_seminar_permission(section.course_id):
                codes.add("INSTRUCTOR_PERMISSION_UNVERIFIED")
            if request.profile.major.startswith("CC-") and not set(
                CORE_PREREQUISITES.get(section.course_id, ())
            ) <= completed:
                codes.add("PREREQ_UNMET")
            if request.profile.major == "SEAS-CS-BS" and not cs_physics_sequence_matches(section.course_id, completed):
                codes.add("PREREQ_UNMET")
            if section.course_id in completed:
                codes.add("ALREADY_COMPLETED")
            if section.prerequisites is None:
                codes.add("PREREQ_UNKNOWN")
            elif section.prerequisites and not any(set(group) <= completed for group in section.prerequisites):
                codes.add("PREREQ_UNMET")
            if required_discussion_unverified(section, request.term) or not set(section.linked_section_ids) <= section_ids:
                codes.add("LINKED_SECTION_MISSING")
            if not section.meetings:
                codes.add("MEETING_TIME_UNKNOWN")
            else:
                intervals.extend(section.meetings)
        if any(not allowed_times(interval, request.profile) for interval in intervals):
            codes.add("HARD_CONSTRAINT_VIOLATION")
        if any(a.overlaps(b) for a, b in combinations(intervals, 2)):
            codes.add("SECTION_TIME_CONFLICT")
        if any(meeting.overlaps(block) for section in candidate.sections if section.id not in calendar_exempt
               for meeting in section.meetings or [] for block in request.busy_blocks):
            codes.add("CALENDAR_CONFLICT")
        return sorted(codes)

    def filter(self, candidates, request, snapshot, *, calendar_exempt=()):
        valid, rejected = [], []
        for candidate in candidates:
            codes = self.errors(candidate, request, snapshot, calendar_exempt=calendar_exempt)
            if codes:
                rejected.append(Rejection(candidate_id=candidate.id, codes=codes, candidate=candidate))
            else:
                valid.append(candidate)
        return valid, rejected


class TeacherAgent:
    def enrich(self, candidates, snapshot):
        by_section = defaultdict(list)
        for review in snapshot.reviews:
            by_section[review.section_id].append(review)
        return {
            candidate.id: [
                ReviewContext(section_id=section.id, reviews=[
                    review for review in by_section[section.id]
                    if (not review.provider_course_code or review.provider_course_code == section.course_id)
                    and (not review.provider_instructor_name or same_instructor(section.instructor, review.provider_instructor_name))
                ])
                for section in candidate.sections
            ]
            for candidate in candidates
        }


RUBRIC = {"graduation_progress": .38, "course_load": .12, "preference_match": .22,
          "instructor_fit": .20, "workload_balance": .08}


def score_rubric(profile):
    if not profile.preferred_workload:
        return RUBRIC
    base = {name: weight for name, weight in RUBRIC.items() if name != "workload_balance"}
    factor = .85 / sum(base.values())
    return {**{name: weight * factor for name, weight in base.items()}, "workload_balance": .15}


class EvaluationAgent:
    def score(self, candidate, evidence, request, snapshot):
        completed = completed_course_codes(request.profile.completed_courses)
        courses = {s.course_id for s in candidate.sections}
        interests = {x.casefold() for x in request.profile.interests}
        preferred = {" ".join(code.upper().split()) for code in request.profile.preferred_courses}
        credits_by_course = defaultdict(float)
        for section in snapshot.sections:
            credits_by_course[section.course_id] = max(credits_by_course[section.course_id], section.credits)
        candidate_credits = {section.course_id: section.credits for section in candidate.sections if section.credits}
        rules = snapshot.requirements
        remaining = 0.0
        completed_slots = requirement_assignment(rules, completed)
        planned_slots = requirement_assignment(
            rules, completed, sorted(candidate_credits, key=lambda c: (-candidate_credits[c], c)),
        )
        citations = {s.source.id: s.source for s in candidate.sections}
        rationale = []
        counted = set()
        for index, rule in enumerate(rules):
            outstanding = rule.count - sum(rule_index == index for rule_index, _ in completed_slots)
            remaining += sum(sorted((credits_by_course[c] for c in set(rule.courses) - completed),
                                    reverse=True)[:outstanding])
            applied = sorted({course for (rule_index, _), course in planned_slots.items()
                              if rule_index == index and course in candidate_credits})
            if applied:
                credits = sum(candidate_credits[course] for course in set(applied) - counted)
                counted.update(applied)
                citations[rule.source.id] = rule.source
                detail = f"{credits:g} credits toward" if credits else "also satisfies"
                rationale.append(f"{', '.join(applied)}: {detail} {rule.source.title}.")
        gained = sum(candidate_credits[course] for course in counted)
        redundant = (courses & {course for rule in rules for course in rule.courses}) - counted
        if redundant:
            rationale.append(f"{', '.join(sorted(redundant))} adds no separate requirement credit in this plan.")
        unmatched = set(candidate_credits) - counted - redundant
        if rules and unmatched:
            rationale.append(f"No verified degree requirement was assigned to {', '.join(sorted(unmatched))}.")
        if not gained:
            rationale.append("No additional requirements matched in this snapshot.")
        matches = sorted({
            s.course_id for s in candidate.sections
            if s.course_id in preferred or any(matches_interest(s, interest) for interest in interests)
        })
        if matches:
            rationale.append("Matches your stated preferences: " + ", ".join(matches) + ".")
        for interest in sorted(interests):
            if not any(matches_interest(section, interest) for section in candidate.sections):
                rationale.append(f"This schedule leaves your interest in {interest} open.")
        new_prerequisites = {}
        for section in snapshot.sections:
            if (section.course_id in courses or section.course_id in completed
                    or not (section.course_id in preferred or any(matches_interest(section, interest) for interest in interests))):
                continue
            for option in section.prerequisites or []:
                missing = set(option) - completed
                if missing and missing <= candidate_credits.keys():
                    new_prerequisites.setdefault(section.course_id, (missing, section.source))
                    break
        for course, (prereqs, source) in sorted(new_prerequisites.items())[:3]:
            rationale.append(f"Completing {', '.join(sorted(prereqs))} would meet the listed prerequisites for {course}.")
            citations[source.id] = source
        reviews = [r for item in evidence for r in item.reviews]
        for review in reviews:
            citations[review.source.id] = review.source

        section_fit = []
        for item in evidence:
            fits = [review.fit for review in item.reviews if review.fit is not None]
            if fits:
                section_fit.append(sum(fits) / len(fits))
        workload, fit_notes = assess_workload(
            candidate, evidence, request.profile.preferred_workload, request.workload_target,
        )
        if class_hours := peak_weekly_class_hours(candidate.sections):
            rationale.append(f"The busiest published week has {class_hours:g} scheduled class hours. "
                             "Allow additional time for coursework outside class.")
        rationale.extend(fit_notes)
        if workload is None:
            workload, estimate_notes = estimated_workload_fit(candidate, evidence, request.profile.preferred_workload)
            rationale.extend(estimate_notes)
            if estimate_notes:
                source = Citation(id="columbia-course-levels", kind="policy",
                                  title="Columbia course numbering", url=COURSE_LEVEL_GUIDE)
                citations[source.id] = source
        preference_count = len(preferred) + len(interests)
        preference_hits = len(preferred & courses) + sum(
            min(2, max((matches_interest(section, interest) for section in candidate.sections), default=0)) / 2
            for interest in interests
        )
        for interest in sorted(interests):
            catalog_matches = sorted({s.course_id for s in candidate.sections if interest_evidence(s, interest) == "catalog topics"})
            if catalog_matches:
                rationale.append(f"Catalog topics related to {interest}: {', '.join(catalog_matches)}.")
            subject_matches = sorted({s.course_id for s in candidate.sections if interest_evidence(s, interest) == "subject area"})
            if subject_matches:
                rationale.append(f"Courses in the subject area for {interest}: {', '.join(subject_matches)}.")
        instructor_signals = []
        if request.profile.preferred_instructors:
            preferred_names = request.profile.preferred_instructors
            named_matches = {
                name for name in preferred_names
                if any(same_instructor(s.instructor, name) for s in candidate.sections)
            }
            instructor_signals.append(len(named_matches) / len(preferred_names))
            rationale.append("Preferred professors on this schedule: " + (", ".join(sorted(named_matches)) or "none") + ".")
        if request.profile.preferred_teaching_styles:
            styles = request.profile.preferred_teaching_styles
            matched_styles = [style for style in styles if any(review_supports_style(r, style) for r in reviews)]
            if matched_styles:
                instructor_signals.append(len(matched_styles) / len(styles))
                rationale.append("Teaching styles supported by matched reviews: " + ", ".join(matched_styles) + ".")
            else:
                rationale.append("Matched reviews do not establish the requested teaching styles.")
        instructor_fit = (sum(instructor_signals) / len(instructor_signals) if instructor_signals else
                          sum(section_fit) / len(section_fit)
                          if section_fit and not request.profile.preferred_teaching_styles else None)
        components = {
            "graduation_progress": min(1, gained / min(remaining, request.profile.max_credits)) if remaining else None,
            "preference_match": preference_hits / preference_count if preference_count else None,
            "instructor_fit": instructor_fit,
            "workload_balance": workload,
        }
        policy = load_guidance(request.profile.major)
        course_total = count_courses(candidate.sections)
        if policy:
            source = Citation(id="school-course-load", kind="policy",
                              title=f"{policy['school']} course-load guidance", url=policy["source"])
            citations[source.id] = source
            if policy["targets"]:
                credit_fit = min(1, candidate.credits / policy["average_credits"])
                count_target = next(iter(recommendation_counts(request.profile)), policy["targets"][0])
                count_fit = min(1, course_total / count_target)
                components["course_load"] = (credit_fit + count_fit) / 2
            rationale.append(f"{course_total} courses and {candidate.credits:g} credits. {policy['description']}")
        for section, item in zip(candidate.sections, evidence):
            matches = [r.fit for r in item.reviews if r.fit is not None]
            rating = f"mean review fit {sum(matches) / len(matches) * 100:.0f}%" if matches else ""
            review_note = (f"{len(item.reviews)} matched reviews, {rating}" if matches else
                           f"{len(item.reviews)} matched reviews; no numeric fit" if item.reviews
                           else "no matched reviews")
            rationale.append(f"{section.course_id} · {section.instructor or 'Instructor pending'} · {review_note}.")
            if item.reviews:
                rationale.append(next((f"{section.course_id} review · {r.workload}" for r in item.reviews if r.workload),
                                      f"{section.course_id} has no reliable workload rating in the matched reviews."))
            if section.catalog_expectations:
                rationale.append(f"{section.course_id} · Bulletin describes {', '.join(section.catalog_expectations)}.")
            if published := published_coursework(section):
                label, assignments, source = published
                citations[source.id] = source
                rationale.append(f"{section.course_id} · {label} describes {', '.join(assignments)}.")
            hours = [values for review in item.reviews if (values := reported_weekly_hours(review))]
            if hours:
                low = min(bounds[0] for bounds in hours)
                high = max(bounds[1] for bounds in hours)
                time = f"{low:g}–{high:g}" if low != high else f"{low:g}"
                rationale.append(f"{section.course_id} · {len(hours)} matched student reviews report {time} hours per week."
                                 " The reviews may count class time differently.")

        weights = score_rubric(request.profile)
        # Unavailable evidence remains null. Its weight contributes to neither side of the average.
        active = [(weights[name], value) for name, value in components.items() if value is not None]
        score = sum(weight * value for weight, value in active) / sum(weight for weight, _ in active) if active else 0.0
        return ScoredCandidate(candidate=candidate, instructor_context=evidence, score=score,
                               components=components, citations=list(citations.values()), rationale=rationale,
                               instructor_coverage=len(section_fit) / len(candidate.sections))

    def choose(self, valid, contexts, request, snapshot, previous=(), *, focus=None):
        old_courses = {s.course_id for s in previous}
        old_sections = {s.id for s in previous}
        missing = {candidate.id: len(focus.missing(candidate, contexts[candidate.id])) if focus else 0
                   for candidate in valid}
        sequence = sequence_courses(request.profile, snapshot.requirements, request.term)
        cs_year = engineering_cs_year_courses(request.profile)
        completed = completed_course_codes(request.profile.completed_courses)
        major_courses = major_course_codes(request.profile.major, snapshot.sections, snapshot.requirements)
        preferred = {" ".join(code.upper().split()) for code in request.profile.preferred_courses}
        minor = planning_minor(request.profile) if not previous and not focus else None
        minor_courses = preference_courses(snapshot.sections, minor) if minor else set()
        final_term = request.term == request.profile.graduation_term
        technical = applied_math_bs_technical_codes(request.profile.major, snapshot.sections)
        major_focus = 3 if (request.profile.major in {APMA_CODE, "SEAS-MECE-BS", "SEAS-EEE-BS"} or (
            request.profile.year >= 4 and request.profile.major.endswith(("-CS-BS", "-CS-BA"))
        )) else 2

        def key(result):
            candidate = result.candidate
            courses = {s.course_id for s in candidate.sections if s.credits}
            credited = course_requirement_priorities(snapshot.requirements, completed, courses)
            levels = Counter(credited.values())
            professors = sum(
                any(same_instructor(s.instructor, name) for s in candidate.sections)
                for name in request.profile.preferred_instructors
            )
            unrelated = sum(
                section.credits > 0 and section.course_id not in credited
                and section.course_id not in major_courses and section.course_id not in preferred
                and not any(matches_interest(section, interest) for interest in request.profile.interests)
                and not any(same_instructor(section.instructor, name) for name in request.profile.preferred_instructors)
                for section in candidate.sections
            )
            interest_matches = [tuple(matches_interest(section, interest) for section in candidate.sections
                                      if section.credits) for interest in request.profile.interests]
            interest_coverage = sum(any(strengths) for strengths in interest_matches)
            direct_interest_coverage = sum(DIRECT_INTEREST_MATCH in strengths for strengths in interest_matches)
            interest_fit = sum(sum(sorted((strength for strength in strengths if strength), reverse=True)[:2])
                               for strengths in interest_matches)
            major_count = len(courses & major_courses)
            cs_related = cs_degree_related(request.profile, candidate.sections, snapshot.requirements, major_courses,
                                            credited=credited)
            minor_fit = bool(courses & minor_courses)
            concentration = 0
            related_electives = 0
            if ((request.profile.major == "SEAS-CS-BS" and request.profile.year >= 4)
                    or (not snapshot.demo and request.profile.major.endswith(("-CS-BS", "-CS-BA")))):
                related_electives = sum(
                    1 for section in candidate.sections if section.credits and credited.get(section.course_id) == 1
                    and (major_adjacent(section.course_id)
                         or any(matches_interest(section, interest) for interest in request.profile.interests))
                )
                concentration = max(0, sum(
                    1 for section in candidate.sections if section.credits
                    and credited.get(section.course_id, 0) < 2
                    and is_unrequested_quantitative(section, request.profile)
                ) - 2)
            progress_tier = (
                -sum(course in sequence and priority >= (3 if snapshot.demo else 2) for course, priority in credited.items()),
                -levels[4], -levels[2], -levels[3],
                -sum(course in cs_year and priority >= 2 for course, priority in credited.items()),
                -len(courses & preferred), -professors if snapshot.demo else 0,
                -major_count if request.profile.major == APMA_CODE else 0,
                -len(courses & technical),
                -levels[1] if final_term and (minor or request.profile.interests) else 0,
                -interest_coverage if not snapshot.demo else 0, -direct_interest_coverage if not snapshot.demo else 0,
                -interest_fit if not snapshot.demo else 0,
                -(major_count if snapshot.demo else min(major_count, major_focus)), -professors,
                -major_count, -minor_fit,
                concentration, -len(courses & cs_related) if not snapshot.demo else 0,
                -sum(major_adjacent(code) for code in courses & technical),
                -related_electives, -levels[1],
                unrelated if not snapshot.demo else 0,
            )
            elective_departments = {course.split()[0] for course in courses - major_courses
                                    if credited.get(course, 0) <= 1}
            elective_variety = min(3, len(elective_departments))
            if not previous:
                return missing[candidate.id], progress_tier, 0, 0, -result.score, -elective_variety, candidate.id
            sections = {s.id for s in candidate.sections}
            return (missing[candidate.id], progress_tier, len(old_courses ^ courses), len(old_sections ^ sections),
                    -result.score, -elective_variety, candidate.id)

        with span("tool", "Score and compare feasible candidates") as details:
            scored = [self.score(candidate, contexts[candidate.id], request, snapshot) for candidate in valid]
            ranks = {result.candidate.id: key(result) for result in scored}
            ranked = sorted(scored, key=lambda result: ranks[result.candidate.id])
            winner, *alternatives = ranked
            winning_rank = ranks[winner.candidate.id]
            for item in alternatives:
                rank = ranks[item.candidate.id]
                if rank[0] > winning_rank[0]:
                    explanation = "Matches fewer of the requested schedule changes."
                elif rank[1] > winning_rank[1]:
                    explanation = ("The recommended schedule better fits the published degree sequence, "
                                   "specific requests, or coursework in the major.")
                elif rank[2:4] > winning_rank[2:4]:
                    explanation = "Would change more of the current schedule."
                elif item.score < winner.score:
                    comparable = [name for name in score_rubric(request.profile) if item.components.get(name) is not None
                                  and winner.components.get(name) is not None
                                  and item.components[name] < winner.components[name]]
                    label = ", ".join(name.replace("_", " ") for name in comparable)
                    explanation = (f"Lower overall rubric score. Weaker on {label}." if label else
                                   "Lower overall rubric score across available evidence.")
                else:
                    explanation = "Equal score and change count. The stable candidate order broke the tie."
                item.ranking_reason = explanation
            details["scores"] = [
                {"candidate_id": item.candidate.id, "score": round(item.score, 4),
                 "components": item.components, "rank_key": ranks[item.candidate.id][:-1]}
                for item in scored
            ]
            details["winner"] = winner.candidate.id
            return winner, alternatives


class PlanningWorkflow:
    def __init__(self):
        self.preferences = PreferencesAgent()
        self.scheduling = SchedulingAgent()
        self.validator = Validator()
        self.teacher = TeacherAgent()
        self.evaluation = EvaluationAgent()

    def run(self, request: PlanInput, snapshot: TermSnapshot, previous=(), *, focus=None):
        prepared = self.prepare(request, snapshot, previous, focus=focus)
        if isinstance(prepared, Blocked):
            return prepared
        return self.finish(request, snapshot, prepared, previous, focus=focus)

    def prepare(self, request, snapshot, previous=(), *, focus=None):
        if (request.term, request.profile.major) != (snapshot.term, snapshot.major):
            return Blocked(codes=["SNAPSHOT_UNAVAILABLE"], message="This major and term have no available snapshot.")
        targets = self.recommendation_targets(request, snapshot, focus)
        minimum = minimum_recommended_courses(request.profile.major)
        if targets and minimum and targets[0] < minimum:
            return Blocked(snapshot_id=snapshot.id, codes=["BELOW_RECOMMENDED_COURSE_COUNT"],
                           message=f"The planner recommends at least {minimum} courses for {load_guidance(request.profile.major)['school']}.",
                           suggested_change=f"Ask for a {minimum}-course plan, or name a course you want to drop from an existing plan.")
        calendar_exempt = (focus.locked_sections or ()) if focus and request.google_calendar_ids else ()
        with span("agent", "Preferences Agent", context={
            "term": request.term, "major": request.profile.major, "snapshot_id": snapshot.id,
            "profile_fields_present": sorted(request.profile.model_fields_set),
            "requirement_ids": [rule.source.id for rule in snapshot.requirements],
        }) as agent, span("skill", "Prioritize courses and requirements") as details:
            section_pool = None
            if not snapshot.demo:
                with span("tool", "Find open, eligible sections") as eligibility:
                    section_pool = eligible_sections(snapshot.sections, request, calendar_exempt=calendar_exempt)
                    eligibility.update(eligible_sections=len(section_pool), source_sections=len(snapshot.sections))
            groups = self.preferences.order(request, snapshot, section_pool=section_pool)
            details["course_groups"] = len(groups)
            titles = list(dict.fromkeys(r.source.title for r in snapshot.requirements))
            agent["summary"] = (
                f"Read the {request.term} catalog snapshot and ranked {len(groups)} course groups using "
                f"{len(snapshot.requirements)} published rules ({', '.join(titles) or 'none'}), prior completion, "
                f"subject preferences and the {request.profile.min_credits:g}–{request.profile.max_credits:g} credit range. "
                f"Leading course groups were {', '.join(group[0].course_id for group in groups[:5]) or 'unavailable'}."
            )
        with span("agent", "Scheduling Agent", context={
            "snapshot_id": snapshot.id, "course_groups": len(groups),
            "availability_block_count": len(request.busy_blocks), "repair": bool(previous),
        }) as agent:
            with span("tool", "Generate bounded section combinations") as details:
                candidates, limited = [], False
                for target in targets or (request.profile.course_count,):
                    target_profile = request.profile.model_copy(update={"course_count": target})
                    target_request = request.model_copy(update={"profile": target_profile})
                    candidates, capped = self.scheduling.generate(
                        groups, target_request, previous=previous, use_load_target=not snapshot.demo,
                        requirements=snapshot.requirements, focus=focus,
                    )
                    limited |= capped
                    if candidates:
                        break
                details.update(candidate_ids=[c.id for c in candidates], search_limited=limited)
            shapes = ", ".join(f"{count_courses(c.sections)} courses/{c.credits:g} credits" for c in candidates)
            agent["summary"] = (
                f"Built {len(candidates)} schedules from {sum(map(len, groups))} eligible section records "
                f"after checking {len(request.busy_blocks)} availability blocks. Candidate loads: {shapes or 'none'}."
            )
        with span("validator", "Validator", context={"candidate_ids": [c.id for c in candidates]}) as agent, span(
            "tool", "Check hard schedule constraints",
            context={"checks": ["prerequisites", "credits", "section status", "linked sections", "overlaps", "availability"]},
        ) as details:
            valid, rejected = self.validator.filter(candidates, request, snapshot, calendar_exempt=calendar_exempt)
            details.update(accepted_ids=[c.id for c in valid],
                           rejected=[item.model_dump(exclude={"candidate"}) for item in rejected])
            issues = dict(Counter(code for item in rejected for code in item.codes))
            reasons = ", ".join(f"{code.lower().replace('_', ' ')} ({total})" for code, total in issues.items())
            agent["summary"] = (
                f"Checked course and calendar conflicts, section status, prerequisites, linked sections and "
                f"credit and course-count limits. {len(valid)} of {len(candidates)} candidates passed. "
                f"Rejection reasons: {reasons or 'none'}."
            )
        if valid and not snapshot.demo and not previous and not focus and request.profile.major in MAJORS:
            major_code = request.profile.major
            major_courses = major_course_codes(major_code, snapshot.sections, snapshot.requirements)
            major_courses.update(course for rule in snapshot.requirements if requirement_priority(rule) >= 3
                                 for course in rule.courses)
            major_courses.update(applied_math_bs_technical_codes(major_code, snapshot.sections))
            planned_major_minimum = 2 if major_code == APMA_CODE else 1
            valid = [candidate for candidate in valid
                     if len({section.course_id for section in candidate.sections if section.credits}
                            & major_courses) >= planned_major_minimum]
            if not valid:
                options = [group[0].course_id for group in groups if group[0].course_id in major_courses][:5]
                return Blocked(
                    snapshot_id=snapshot.id, search_limited=limited, rejections=rejected,
                    codes=["MAJOR_FIT_UNAVAILABLE"],
                    message=f"I couldn’t verify a full schedule with enough coursework for {MAJORS[major_code].name}.",
                    suggested_change=("Eligible courses to check individually in Vergil include " + ", ".join(options) + "."
                                      if options else "No open major courses matched the available prerequisite and schedule information."),
                )
        if not valid:
            counts = Counter(code for rejection in rejected for code in rejection.codes)
            suggestion = None
            if request.busy_blocks and not request.google_calendar_ids and "CALENDAR_CONFLICT" in counts:
                for index, block in enumerate(request.busy_blocks):
                    relaxed = request.model_copy(update={"busy_blocks": [
                        other for i, other in enumerate(request.busy_blocks) if i != index
                    ]})
                    if any(not self.validator.errors(c, relaxed, snapshot) for c in candidates):
                        suggestion = f"If flexible, remove the block {block.start.isoformat()} to {block.end.isoformat()}."
                        break
            if request.profile.major == APPLIED_MATH_MS:
                options = list(dict.fromkeys(
                    f"{group[0].course_id} — {group[0].title}" for group in groups
                ))[:5]
                advice = ("Individually eligible sections to check in Vergil: " + ", ".join(options) + "."
                          if options else "Check open APMA sections and ask APAM about prerequisites or approved alternatives.")
                return Blocked(snapshot_id=snapshot.id, search_limited=limited, rejections=rejected,
                               codes=["RECOMMENDED_LOAD_UNAVAILABLE", *counts],
                               message=f"I couldn’t verify a {request.profile.min_credits:g}–{request.profile.max_credits:g} "
                                       "credit schedule using only classes that count toward Applied Mathematics MS.",
                               suggested_change=advice)
            if targets:
                counts_text = " or ".join(map(str, targets))
                return Blocked(
                    snapshot_id=snapshot.id, search_limited=limited, rejections=rejected,
                    codes=["RECOMMENDED_LOAD_UNAVAILABLE", *counts],
                    message=f"I couldn't find a verified {counts_text}-course schedule within your current credit and availability limits.",
                    suggested_change=suggestion or "If your credit limit or availability is flexible, tell me what I can adjust.",
                )
            return Blocked(snapshot_id=snapshot.id, search_limited=limited, rejections=rejected,
                           codes=[code for code, _ in counts.most_common()] or ["NO_CANDIDATES"],
                           suggested_change=suggestion,
                           message=("No valid schedule found within the search limit."
                                    if limited else "No valid schedule matches these inputs."))
        return candidates, valid, limited, rejected

    @staticmethod
    def recommendation_targets(request, snapshot, focus):
        if snapshot.demo or (focus and focus.locked_sections is not None):
            return ()
        return recommendation_counts(request.profile)

    def revisit(self, request, snapshot, current, *, focus=None, earlier=()):
        targets = self.recommendation_targets(request, snapshot, focus)
        if targets:
            minimum = minimum_recommended_courses(request.profile.major)
            if minimum and targets[0] < minimum:
                return None
        unique = {}
        for run in (current, *earlier):
            for item in (run.recommended, *run.alternatives, *run.rejected):
                if item.candidate:
                    unique.setdefault(item.candidate.id, item.candidate)
        candidates = [candidate for candidate in unique.values()
                      if (not targets or count_courses(candidate.sections) == targets[0])
                      and (not focus or (focus.keeps_sections(candidate) and focus.accepts_additions(candidate.sections)))]
        previous = current.recommended.candidate.sections
        calendar_exempt = (focus.locked_sections or ()) if focus and request.google_calendar_ids else ()
        with span("validator", "Validator · review existing candidates") as details:
            valid, rejected = self.validator.filter(candidates, request, snapshot, calendar_exempt=calendar_exempt)
            details.update(checked=len(candidates), eligible=len(valid),
                           summary=f"Rechecked {len(candidates)} existing schedules against the updated request. "
                                   f"{len(valid)} passed the updated hard constraints.")
        if not valid:
            return None
        if focus:
            with span("skill", "Match requested changes in existing schedules") as details:
                evidence = self.teacher.enrich(valid, snapshot)
                matches = sum(not focus.missing(candidate, evidence[candidate.id]) for candidate in valid)
                details["matching_candidates"] = matches
                details["summary"] = f"{matches} valid existing schedules matched the requested changes."
            if not matches:
                return None
        result = self.finish(request, snapshot, (candidates, valid, current.search_limited, rejected), previous, focus=focus)
        note = (
            "Revalidated existing alternatives. Your current schedule already matches the request."
            if result.recommended.candidate.id == current.recommended.candidate.id
            else "Revalidated existing alternatives and ranked the matches with the Evaluation Agent."
        )
        return result.model_copy(update={
            "revision_note": note,
        })

    def finish(self, request, snapshot, prepared, previous=(), *, focus=None):
        candidates, valid, limited, rejected = prepared
        with span("agent", "Teacher Agent", context={"candidate_ids": [c.id for c in valid]}) as agent, span("tool", "Attach snapshot review evidence") as details:
            contexts = self.teacher.enrich(valid, snapshot)
            details["coverage"] = {
                id_: [review.source.id for item in evidence for review in item.reviews]
                for id_, evidence in contexts.items()
            }
            sections = {section.id: section for candidate in valid for section in candidate.sections}
            reviews = {item.section_id: item.reviews for evidence in contexts.values() for item in evidence}
            coverage = ", ".join(f"{section.course_id} ({section.instructor or 'instructor pending'}, "
                                 f"{len(reviews[section.id])} reviews)" for section in sections.values())
            agent["summary"] = f"Attached instructor evidence to all {len(valid)} valid candidates. Section coverage: {coverage}."
        with span("agent", "Evaluation Agent", context={"candidate_ids": [c.id for c in valid]}) as agent, span(
            "skill", "Select best feasible schedule"
        ):
            winner, alternatives = self.evaluation.choose(valid, contexts, request, snapshot, previous, focus=focus)
            factors = ", ".join(f"{name.replace('_', ' ')} {value:.0%}" if value is not None
                                else f"{name.replace('_', ' ')} unavailable" for name, value in winner.components.items())
            classes = ", ".join(f"{s.course_id} with {s.instructor or 'instructor pending'}" for s in winner.candidate.sections)
            agent["summary"] = (
                f"Ranked {len(valid)} valid schedules and recommended {classes}. "
                f"The weighted score was {winner.score * 10:.2f}/10. Component scores: {factors}. "
                + (f"The next candidate scored {alternatives[0].score * 10:.2f}/10. {alternatives[0].ranking_reason}"
                   if alternatives else "There were no other valid candidates in this run.")
            )
        policy = load_guidance(request.profile.major)
        warnings = list(snapshot.warnings)
        major_fit_note = None
        if not snapshot.demo and snapshot.requirements:
            major_courses = major_course_codes(request.profile.major, snapshot.sections, snapshot.requirements)
            completed = completed_course_codes(request.profile.completed_courses)
            courses = {section.course_id for section in winner.candidate.sections if section.credits}
            credited = course_requirement_priorities(snapshot.requirements, completed, courses)
            related = (courses & major_courses) | {course for course, priority in credited.items() if priority >= 3}
            if request.profile.major not in MODELED_PROGRAMS and related:
                major_fit_note = (f"{len(related)} of {len(courses)} courses are in your major’s subject area. "
                                  "Check elective credit in Stellic.")
            elif related:
                major_fit_note = f"{len(related)} of {len(courses)} courses are in your major or advance a published major requirement."
                if len(related) * 2 < len(courses):
                    major_fit_note += " Check open sections and prerequisites for other ways to advance your major this term."
            elif applied_math_bs_technical_codes(request.profile.major, winner.candidate.sections):
                major_fit_note = ("The schedule includes Applied Mathematics technical elective options. "
                                  "The search found no direct major coursework that fit.")
            else:
                major_fit_note = ("The search found no major coursework that fit this schedule. "
                                  "Review available sections, prerequisites and time constraints before saving.")
        priorities = {rule.source.id: requirement_priority(rule) for rule in snapshot.requirements}
        if snapshot.requirements and not any(
            priorities.get(source.id, 0) >= 3 for source in winner.citations
        ):
            completed = completed_course_codes(request.profile.completed_courses)
            major_rules = [rule for rule in snapshot.requirements if priorities[rule.source.id] >= 3]
            assigned = requirement_assignment(major_rules, completed)
            outstanding = {
                course for i, rule in enumerate(major_rules)
                if sum(j == i for j, _ in assigned) < rule.count
                for course in rule.courses if course not in completed
            }
            offerings = [section for section in snapshot.sections if section.course_id in outstanding]
            blockers = Counter()
            for section in offerings:
                if section.status != "open":
                    blockers["closed or unconfirmed"] += 1
                elif needs_college_seminar_permission(section.course_id):
                    blockers["require instructor permission"] += 1
                elif section.prerequisites is None:
                    blockers["have unverified prerequisites"] += 1
                elif section.prerequisites and not any(set(option) <= completed for option in section.prerequisites):
                    blockers["have unmet prerequisites"] += 1
            if any(priorities.get(source.id) in {1, 2} for source in winner.citations):
                warnings.append("This schedule covers school requirements or general technical electives. The candidate search did not find a feasible schedule with more direct major progress.")
            else:
                warnings.append("The candidate search could not verify new major or Core progress. Check remaining requirements and options with your advisor.")
            if blockers:
                warnings.append("Published sections for outstanding major requirements include: " +
                                "; ".join(f"{count} {reason}" for reason, count in blockers.most_common()) + ".")
        if policy and policy["average_credits"] and winner.candidate.credits < policy["average_credits"]:
            warnings.append(
                f"This schedule is below the school's {policy['average_credits']:g}-credit average for eight-term "
                "graduation. Check accumulated credits and remaining requirements when planning future terms."
            )
        preference_notes = interest_fit_notes(request, snapshot, winner.candidate, alternatives) if (
            request.profile.interests and not snapshot.demo
        ) else []
        if not snapshot.demo and request.profile.major == APMA_CODE:
            technical = applied_math_bs_technical_codes(APMA_CODE, winner.candidate.sections)
            assigned = course_requirement_priorities(
                snapshot.requirements, completed_course_codes(request.profile.completed_courses),
                {section.course_id for section in winner.candidate.sections if section.credits},
            )
            technical.difference_update(course for course, priority in assigned.items() if priority >= 2)
            if technical:
                preference_notes.append("Applied Mathematics technical elective options include " +
                                        ", ".join(sorted(technical)) + ". Confirm elective credit with your adviser.")
        if (minor := planning_minor(request.profile)) and not snapshot.demo:
            minor_courses = preference_courses(snapshot.sections, minor)
            matches = sorted({s.course_id for s in winner.candidate.sections} & minor_courses)
            alternatives_with_minor = sorted({s.course_id for item in alternatives
                                              for s in item.candidate.sections} & minor_courses)
            if matches:
                preference_notes.append(f"Related to your {minor} minor: {', '.join(matches)}. Confirm minor credit in Stellic.")
            elif alternatives_with_minor:
                preference_notes.append(
                    f"Other valid schedules include {', '.join(alternatives_with_minor[:3])} for your {minor} minor. "
                    "The recommended schedule prioritizes your degree progress. Confirm minor credit in Stellic."
                )
            else:
                preference_notes.append(f"The search found no verified fit for your {minor} minor within this schedule.")
        return ScheduleResult(plan_id=uuid4(), snapshot_id=snapshot.id, source_as_of=snapshot.as_of,
                              demo=snapshot.demo, scoring_version=SCORING_VERSION, warnings=warnings, generated_count=len(candidates),
                              validated_count=len(valid), search_limited=limited, recommended=winner,
                              alternatives=alternatives, rejected=rejected, rubric=score_rubric(request.profile),
                              load_guidance=policy["description"] if policy else None, major_fit_note=major_fit_note,
                              interest_fit_notes=preference_notes)
