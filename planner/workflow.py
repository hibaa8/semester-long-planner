from collections import Counter, defaultdict
from dataclasses import dataclass
from types import SimpleNamespace
from hashlib import sha256
from itertools import combinations
from time import monotonic
from uuid import uuid4
from zoneinfo import ZoneInfo

from .tracing import span
from .course_load import count_courses, load_guidance
from .coursework import assess_coursework, coursework_evidence
from .preference_evidence import matches_interest, review_supports_style, same_instructor
from .programs import CORE_PREREQUISITES, needs_college_seminar_permission
from .schema import (
    Blocked, Candidate, Citation, PlanInput, Rejection, ReviewContext, ScheduleResult,
    ScoredCandidate, Section, TermSnapshot,
)

NEW_YORK = ZoneInfo("America/New_York")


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


@dataclass(frozen=True)
class RevisionFocus:
    courses: tuple[str, ...] = ()
    interests: tuple[str, ...] = ()
    instructors: tuple[str, ...] = ()
    styles: tuple[str, ...] = ()
    workflow: str | None = None
    workload: str | None = None
    excluded_candidate: str | None = None

    def section_priority(self, section):
        code = section.course_id.upper().replace(" ", "")
        return sum(code == value.upper().replace(" ", "") for value in self.courses) + sum(
            bool(matches_interest(section, value)) for value in self.interests
        ) + sum(same_instructor(section.instructor, value) for value in self.instructors)

    def missing(self, candidate, contexts):
        sections = candidate.sections
        codes = {s.course_id.upper().replace(" ", "") for s in sections}
        workflow = workload = None
        if self.workflow or self.workload:
            profile = SimpleNamespace(preferred_workflow=self.workflow, preferred_workload=self.workload)
            workflow, workload, _, _ = assess_coursework(candidate, contexts, profile)
        return [
            *(f"course {value}" for value in self.courses if value.upper().replace(" ", "") not in codes),
            *(f"subject {value}" for value in self.interests if not any(matches_interest(s, value) for s in sections)),
            *(f"professor {value}" for value in self.instructors if not any(same_instructor(s.instructor, value) for s in sections)),
            *(f"review evidence for {value}" for value in self.styles
              if not any(review_supports_style(review, value) for item in contexts for review in item.reviews)),
            *(["requested coursework format"] if self.workflow and not workflow else []),
            *(["requested workload fit"] if self.workload and workload != 1.0 else []),
            *(["a different schedule"] if candidate.id == self.excluded_candidate else []),
        ]


def requirement_assignment(requirements, completed, planned=()):
    """Assign a course to one requirement slot, rematching overlapping choices as needed."""
    choices = defaultdict(list)
    for rule_index, rule in enumerate(requirements):
        for slot in range(rule.count):
            for course in rule.courses:
                choices[course].append((rule_index, slot))
    assignment = {}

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
                option for option in choices[previous] if requirements[option[0]].source.id.startswith("seas-cs-math-")
            ]
            if place(previous, visited, options):
                assignment[slot] = course
                return True
        return False

    for course in [*sorted(completed, key=lambda value: (len(choices[value]), value)), *planned]:
        options = choices[course]
        if course == "MATH UN2015":
            math_options = [option for option in options if requirements[option[0]].source.id.startswith("seas-cs-math-")]
            if math_options:
                for option in math_options:
                    place(course, set(), [option])
                continue
        place(course, set(), options)
    return assignment


class PreferencesAgent:
    def order(self, request: PlanInput, snapshot: TermSnapshot) -> list[list[Section]]:
        completed = {" ".join(code.upper().split()) for code in request.profile.completed_courses}
        interests = set(request.profile.interests)
        preferred = {" ".join(code.upper().split()) for code in request.profile.preferred_courses}
        assigned = requirement_assignment(snapshot.requirements, completed)
        needed = defaultdict(int)
        for index, rule in enumerate(snapshot.requirements):
            if sum(rule_index == index for rule_index, _ in assigned) >= rule.count:
                continue
            priority = 1 if rule.source.id.startswith("cc-core-") else 2
            for course in rule.courses:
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
        groups = defaultdict(list)
        for section in snapshot.sections:
            groups[section.course_id].append(section)

        def key(group):
            course = group[0].course_id
            match = max((matches_interest(s, interest) for s in group for interest in interests), default=0)
            teacher = any(same_instructor(s.instructor, name) for s in group
                          for name in request.profile.preferred_instructors)
            workflow = request.profile.preferred_workflow
            format_rank = 0
            if workflow:
                supported = coursework_evidence(group[0])
                format_rank = 2 if workflow in supported["catalog"] else int(workflow in supported["community"])
            possible = any(
                s.status == "open" and s.meetings is not None and s.prerequisites is not None
                and (not s.prerequisites or any(set(group) <= completed for group in s.prerequisites))
                for s in group
            )
            sophomore_foundation = (
                request.profile.major == "SEAS-CS-BS" and request.profile.year == 2
                and course in {"COMS W3157", "COMS W3203", "MATH UN2015"}
            )
            return (not possible, course in completed, not sophomore_foundation,
                    -needed[course], course not in preferred, not teacher, -format_rank, -match, course not in unlocks, course)

        return sorted(groups.values(), key=key)


class SchedulingAgent:
    def generate(self, groups, request: PlanInput, *, limit=10, previous=(), use_load_target=False,
                 requirements=(), focus=None):
        """Generate bounded hypotheses. The independent validator decides validity."""
        start = monotonic()
        examined = 0
        preferred_order = {section.id for section in previous}
        groups = sorted(groups, key=lambda group: (
            -max(map(focus.section_priority, group)) if focus else 0,
            not any(s.id in preferred_order for s in group),
        ))
        bundles = []
        for group in groups:
            by_id = {section.id: section for section in group}
            choices = {}
            for section in group:
                members = {section.id}
                pending = [section]
                while pending:
                    for linked in pending.pop().linked_section_ids:
                        if linked in by_id and linked not in members:
                            members.add(linked)
                            pending.append(by_id[linked])
                bundle = tuple(by_id[id_] for id_ in sorted(members))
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

        limited = False
        guided = use_load_target or request.profile.course_count is not None
        memberships = defaultdict(list)
        for index, rule in enumerate(requirements):
            for course in rule.courses:
                memberships[course].append(index)
        exclusive = {course: indices[0] for course, indices in memberships.items()
                     if len(indices) == 1 and requirements[indices[0]].count == 1}
        group_slots = [exclusive.get(group[0].course_id) for group in groups]

        def visit(index, sections, credits, target, meetings):
            nonlocal examined, limited
            examined += 1
            if examined > 20_000 or monotonic() - start > 0.5:
                limited = True
                return
            if credits >= request.profile.min_credits and (target is None or count_courses(sections) == target):
                key = "\n".join(sorted(s.id for s in sections))
                yield Candidate(id=sha256(key.encode()).hexdigest()[:20],
                                sections=sections, credits=credits)
            if target is not None:
                remaining = target - count_courses(sections)
                if remaining <= 0 or len(bundles) - index < remaining:
                    return
            used = {exclusive[s.course_id] for s in sections if s.course_id in exclusive}
            indices = range(index, len(bundles))
            if used:
                indices = sorted(indices, key=lambda i: group_slots[i] in used)
            for i in indices:
                for bundle in bundles[i]:
                    total = credits + sum(s.credits for s in bundle)
                    if total > request.profile.max_credits or limited:
                        continue
                    next_meetings = [m for s in bundle for m in (s.meetings or [])] if guided else []
                    # Keep the targeted search focused on compatible partial combinations.
                    if any(a.overlaps(b) for a in next_meetings for b in meetings):
                        continue
                    yield from visit(i + 1, [*sections, *bundle], total, target, [*meetings, *next_meetings])

        def proposals(target):
            roots = [(i, bundle) for i, choices in enumerate(bundles) for bundle in choices]
            if guided:
                # Give each course a first look before spending the budget on other sections of it.
                roots = [(i, choices[option]) for option in range(max(map(len, bundles), default=0))
                         for i, choices in enumerate(bundles) if option < len(choices)]
            active = [
                visit(i + 1, list(bundle), sum(s.credits for s in bundle), target,
                      [m for s in bundle for m in (s.meetings or [])] if guided else [])
                for i, bundle in roots
                if sum(s.credits for s in bundle) <= request.profile.max_credits
            ]
            while active and not limited:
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
        if target:
            active = [proposals(target)]
        elif use_load_target and policy:
            # Produce a feasible lightweight candidate before spending the bounded
            # search on the school's preferred number of courses.
            active = [proposals(None), proposals(policy["targets"][0])]
        else:
            active = [proposals(None)]

        candidates = {}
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
    def errors(self, candidate: Candidate, request: PlanInput, snapshot: TermSnapshot) -> list[str]:
        canonical = {section.id: section for section in snapshot.sections}
        if any(canonical.get(s.id) != s or s.status != "open" for s in candidate.sections):
            return ["SECTION_NOT_OFFERED"]
        completed = {" ".join(code.upper().split()) for code in request.profile.completed_courses}
        codes = set()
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
        if len(credited_courses) != len(set(credited_courses)):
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
            if section.course_id in completed:
                codes.add("ALREADY_COMPLETED")
            if section.prerequisites is None:
                codes.add("PREREQ_UNKNOWN")
            elif section.prerequisites and not any(set(group) <= completed for group in section.prerequisites):
                codes.add("PREREQ_UNMET")
            if not set(section.linked_section_ids) <= section_ids:
                codes.add("LINKED_SECTION_MISSING")
            if section.meetings is None:
                codes.add("MEETING_TIME_UNKNOWN")
            else:
                intervals.extend(section.meetings)
        if any(not allowed_times(interval, request.profile) for interval in intervals):
            codes.add("HARD_CONSTRAINT_VIOLATION")
        if any(a.overlaps(b) for a, b in combinations(intervals, 2)):
            codes.add("SECTION_TIME_CONFLICT")
        if any(a.overlaps(b) for a in intervals for b in request.busy_blocks):
            codes.add("CALENDAR_CONFLICT")
        return sorted(codes)

    def filter(self, candidates, request, snapshot):
        valid, rejected = [], []
        for candidate in candidates:
            codes = self.errors(candidate, request, snapshot)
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
    reserved = {}
    if profile.preferred_workflow:
        reserved["coursework_fit"] = .12
    if profile.preferred_workload:
        reserved["workload_balance"] = .15
    if not reserved:
        return RUBRIC
    base = {name: weight for name, weight in RUBRIC.items() if name not in reserved}
    factor = (1 - sum(reserved.values())) / sum(base.values())
    return {**{name: weight * factor for name, weight in base.items()}, **reserved}


class EvaluationAgent:
    def score(self, candidate, evidence, request, snapshot):
        completed = {" ".join(code.upper().split()) for code in request.profile.completed_courses}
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
        if not gained:
            rationale.append("No additional requirements matched in this snapshot.")
        matches = sorted({
            s.course_id for s in candidate.sections
            if s.course_id in preferred or any(matches_interest(s, interest) for interest in interests)
        })
        if matches:
            rationale.append("Matches your stated preferences: " + ", ".join(matches) + ".")
        reviews = [r for item in evidence for r in item.reviews]
        for review in reviews:
            citations[review.source.id] = review.source

        section_fit = []
        for item in evidence:
            fits = [review.fit for review in item.reviews if review.fit is not None]
            if fits:
                section_fit.append(sum(fits) / len(fits))
        workflow, workload, fit_notes, fit_sources = assess_coursework(candidate, evidence, request.profile,
                                                                       request.workload_target)
        rationale.extend(fit_notes)
        citations.update({source.id: source for source in fit_sources})
        preference_count = len(preferred) + len(interests)
        preference_hits = len(preferred & courses) + sum(
            max((matches_interest(section, interest) for section in candidate.sections), default=0) / 2
            for interest in interests
        )
        for interest in sorted(interests):
            catalog_matches = sorted({s.course_id for s in candidate.sections if matches_interest(s, interest) == 1})
            if catalog_matches:
                rationale.append(f"Catalog description mentions {interest}: {', '.join(catalog_matches)}.")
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
        if request.profile.preferred_workflow:
            components["coursework_fit"] = workflow
        policy = load_guidance(request.profile.major)
        course_total = count_courses(candidate.sections)
        if policy:
            source = Citation(id="school-course-load", kind="policy",
                              title=f"{policy['school']} course-load guidance", url=policy["source"])
            citations[source.id] = source
            credit_target = policy["average_credits"]
            count_target = request.profile.course_count or policy["targets"][0]
            credit_fit = min(1, candidate.credits / credit_target)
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

        def key(result):
            candidate = result.candidate
            degree_advance = any(source.kind == "requirement" and not source.id.startswith("cc-core-")
                                 for source in result.citations)
            core_advance = any(source.id.startswith("cc-core-") for source in result.citations)
            progress_tier = 0 if degree_advance else 1 if core_advance else 2
            if not previous:
                return missing[candidate.id], 0, 0, progress_tier, -result.score, candidate.id
            courses = {s.course_id for s in candidate.sections}
            sections = {s.id for s in candidate.sections}
            return missing[candidate.id], len(old_courses ^ courses), len(old_sections ^ sections), progress_tier, -result.score, candidate.id

        with span("tool", "Score and compare feasible candidates") as details:
            scored = [self.score(candidate, contexts[candidate.id], request, snapshot) for candidate in valid]
            ranked = sorted(scored, key=key)
            winner, *alternatives = ranked
            for item in alternatives:
                if key(item)[0] > key(winner)[0]:
                    explanation = "Matches fewer of the requested schedule changes."
                elif key(item)[1:3] > key(winner)[1:3]:
                    explanation = "Would change more of the current schedule."
                elif key(item)[3] > key(winner)[3]:
                    explanation = "The recommended schedule advances more directly toward the published degree requirements."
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
                 "components": item.components, "rank_key": key(item)[:-1]}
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
        with span("agent", "Preferences Agent", context={
            "term": request.term, "major": request.profile.major, "snapshot_id": snapshot.id,
            "profile_fields_present": sorted(request.profile.model_fields_set),
            "requirement_ids": [rule.source.id for rule in snapshot.requirements],
        }) as agent, span("skill", "Prioritize courses and requirements") as details:
            groups = self.preferences.order(request, snapshot)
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
            if not snapshot.demo:
                with span("tool", "Find open, eligible sections") as details:
                    completed = {" ".join(code.upper().split()) for code in request.profile.completed_courses}
                    original = sum(map(len, groups))
                    def available(section):
                        if any(not allowed_times(m, request.profile) for m in section.meetings):
                            return False
                        return not any(m.overlaps(block) for m in section.meetings for block in request.busy_blocks)

                    groups = [
                        [s for s in group if s.course_id not in completed and s.status == "open"
                         and not section_excluded(s, request.profile)
                         and s.meetings is not None and s.prerequisites is not None
                         and (not s.prerequisites or any(set(option) <= completed for option in s.prerequisites))
                         and not needs_college_seminar_permission(s.course_id)
                         and (not request.profile.major.startswith("CC-")
                              or set(CORE_PREREQUISITES.get(s.course_id, ())) <= completed)
                         and available(s)]
                        for group in groups
                    ]
                    groups = [group for group in groups if group]
                    details.update(eligible_sections=sum(map(len, groups)), source_sections=original)
            with span("tool", "Generate bounded section combinations") as details:
                candidates, limited = self.scheduling.generate(groups, request, previous=previous,
                                                               use_load_target=not snapshot.demo,
                                                               requirements=snapshot.requirements, focus=focus)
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
            valid, rejected = self.validator.filter(candidates, request, snapshot)
            details.update(accepted_ids=[c.id for c in valid],
                           rejected=[item.model_dump(exclude={"candidate"}) for item in rejected])
            issues = dict(Counter(code for item in rejected for code in item.codes))
            reasons = ", ".join(f"{code.lower().replace('_', ' ')} ({total})" for code, total in issues.items())
            agent["summary"] = (
                f"Checked course and calendar conflicts, section status, prerequisites, linked sections and "
                f"credit and course-count limits. {len(valid)} of {len(candidates)} candidates passed. "
                f"Rejection reasons: {reasons or 'none'}."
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
            return Blocked(snapshot_id=snapshot.id, search_limited=limited, rejections=rejected,
                           codes=[code for code, _ in counts.most_common()] or ["NO_CANDIDATES"],
                           suggested_change=suggestion,
                           message=("No valid schedule found within the search limit."
                                    if limited else "No valid schedule matches these inputs."))
        return candidates, valid, limited, rejected

    def revisit(self, request, snapshot, current, *, focus=None, earlier=()):
        unique = {}
        for run in (current, *earlier):
            for item in (run.recommended, *run.alternatives, *run.rejected):
                if item.candidate:
                    unique.setdefault(item.candidate.id, item.candidate)
        candidates = list(unique.values())
        previous = current.recommended.candidate.sections
        with span("validator", "Validator · review existing candidates") as details:
            valid, rejected = self.validator.filter(candidates, request, snapshot)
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
        if snapshot.requirements and not any(
            source.kind == "requirement" and not source.id.startswith("cc-core-") for source in winner.citations
        ):
            completed = {" ".join(code.upper().split()) for code in request.profile.completed_courses}
            major_rules = [rule for rule in snapshot.requirements if not rule.source.id.startswith("cc-core-")]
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
            if any(source.id.startswith("cc-core-") for source in winner.citations):
                warnings.append("This schedule makes verified Core progress. The candidate search could not verify additional major progress.")
            else:
                warnings.append("The candidate search could not verify new major or Core progress. Check remaining requirements and options with your advisor.")
            if blockers:
                warnings.append("Published sections for outstanding major requirements include: " +
                                "; ".join(f"{count} {reason}" for reason, count in blockers.most_common()) + ".")
        if policy and winner.candidate.credits < policy["average_credits"]:
            warnings.append(
                f"This schedule is below the school's {policy['average_credits']:g}-credit average for eight-term "
                "graduation. Check accumulated credits and remaining requirements when planning future terms."
            )
        return ScheduleResult(plan_id=uuid4(), snapshot_id=snapshot.id, source_as_of=snapshot.as_of,
                              demo=snapshot.demo, scoring_version="columbia-rubric-v5", warnings=warnings, generated_count=len(candidates),
                              validated_count=len(valid), search_limited=limited, recommended=winner,
                              alternatives=alternatives, rejected=rejected, rubric=score_rubric(request.profile),
                              load_guidance=policy["description"] if policy else None)
