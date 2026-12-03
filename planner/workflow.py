from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations, islice
import re
from time import monotonic
from uuid import uuid4
from zoneinfo import ZoneInfo

from .tracing import span
from .schema import (
    Blocked, Candidate, PlanInput, Rejection, ReviewContext, ScheduleResult,
    ScoredCandidate, Section, TermSnapshot,
)


def matches_interest(section, interest):
    tokens = re.findall(r"[a-z0-9]+", interest.casefold())
    wanted = " ".join(tokens)
    if wanted == "ai":
        wanted = "artificial intelligence"
    if wanted == "ml":
        wanted = "machine learning"
    title = " ".join(re.findall(r"[a-z0-9]+", section.title.casefold()))
    return bool(wanted and (wanted in section.topics or f" {wanted} " in f" {title} "))


class PreferencesAgent:
    def order(self, request: PlanInput, snapshot: TermSnapshot) -> list[list[Section]]:
        completed = {" ".join(code.upper().split()) for code in request.profile.completed_courses}
        interests = {item.casefold() for item in request.profile.interests}
        preferred = {" ".join(code.upper().split()) for code in request.profile.preferred_courses}
        needed = {
            course for rule in snapshot.requirements
            if len(completed.intersection(rule.courses)) < rule.count
            for course in rule.courses if course not in completed
        }
        groups = defaultdict(list)
        for section in snapshot.sections:
            groups[section.course_id].append(section)

        def key(group):
            course = group[0].course_id
            matched = any(matches_interest(group[0], interest) for interest in interests)
            possible = any(
                s.status == "open" and s.meetings is not None and s.prerequisites is not None
                and (not s.prerequisites or any(set(group) <= completed for group in s.prerequisites))
                for s in group
            )
            urgent = request.profile.year >= 3 or request.profile.graduation_term == request.term
            priorities = (course not in needed, course not in preferred, not matched) if urgent else (
                course not in preferred, not matched, course not in needed
            )
            sophomore_foundation = (
                request.profile.major == "SEAS-CS-BS" and request.profile.year == 2
                and course in {"COMS W3157", "COMS W3203", "MATH UN2015"}
            )
            return (not possible, course in completed, not sophomore_foundation, *priorities, course)

        return sorted(groups.values(), key=key)


class SchedulingAgent:
    def generate(self, groups, request: PlanInput, *, limit=10, previous=()):
        """Generate bounded hypotheses. The independent validator decides validity."""
        start = monotonic()
        examined = 0
        preferred_order = {section.id for section in previous}
        groups = sorted(groups, key=lambda group: not any(s.id in preferred_order for s in group))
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
                not any(s.id in preferred_order for s in bundle),
                tuple(s.id for s in bundle),
            ))
            bundles.append(choices)

        limited = False

        def visit(index, sections, credits):
            nonlocal examined, limited
            examined += 1
            if examined > 20_000 or monotonic() - start > 0.5:
                limited = True
                return
            if request.profile.min_credits <= credits <= request.profile.max_credits:
                key = "\n".join(sorted(s.id for s in sections))
                yield Candidate(id=sha256(key.encode()).hexdigest()[:20],
                                sections=sections, credits=credits)
            for i in range(index, len(bundles)):
                for bundle in bundles[i]:
                    total = credits + sum(s.credits for s in bundle)
                    if total <= request.profile.max_credits and not limited:
                        yield from visit(i + 1, [*sections, *bundle], total)

        roots = [
            visit(i + 1, list(bundle), sum(s.credits for s in bundle))
            for i, choices in enumerate(bundles)
            for bundle in choices
            if sum(s.credits for s in bundle) <= request.profile.max_credits
        ]

        def proposals():
            active = roots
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

        candidates = list(islice(proposals(), limit))
        return candidates, limited or len(candidates) == limit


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
        earliest = request.profile.earliest_start
        if earliest and any(
            interval.start.astimezone(ZoneInfo("America/New_York")).time() < earliest.replace(tzinfo=None)
            for interval in intervals
        ):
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
                rejected.append(Rejection(candidate_id=candidate.id, codes=codes))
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
                ReviewContext(section_id=section.id, reviews=by_section[section.id])
                for section in candidate.sections
            ]
            for candidate in candidates
        }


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
        remaining = gained = 0.0
        counted = set()
        assigned_completed = set()
        citations = {s.source.id: s.source for s in candidate.sections}
        rationale = []
        for rule in snapshot.requirements:
            math_rule = rule.source.id.startswith("seas-cs-math-")
            shared = {"MATH UN2015"} if math_rule else set()
            options = set(rule.courses)
            matched_completed = sorted(options & completed - (assigned_completed - shared))[:rule.count]
            assigned_completed.update(matched_completed)
            outstanding = max(0, rule.count - len(matched_completed))
            eligible = options - completed
            remaining += sum(sorted((credits_by_course[c] for c in eligible), reverse=True)[:outstanding])
            applied = sorted(eligible & courses - (counted - shared),
                             key=lambda c: (-candidate_credits.get(c, 0), c))[:outstanding]
            credits = sum(candidate_credits.get(course, 0) for course in set(applied) - counted)
            counted.update(applied)
            gained += credits
            if applied:
                citations[rule.source.id] = rule.source
                detail = f"{credits:g} credits toward" if credits else "also satisfies"
                rationale.append(f"{', '.join(applied)}: {detail} {rule.source.title}.")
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
        section_workloads = []
        for item in evidence:
            fits = [review.fit for review in item.reviews if review.fit is not None]
            workloads = [review.heavy for review in item.reviews if review.heavy is not None]
            if fits:
                section_fit.append(sum(fits) / len(fits))
            if workloads:
                section_workloads.append(sum(workloads) / len(workloads))
        workload = None
        if request.workload_target is not None and len(section_workloads) == len(candidate.sections):
            workload = max(0.0, 1 - abs(sum(section_workloads) - request.workload_target) / len(candidate.sections))
        preference_count = len(preferred) + len(interests)
        preference_hits = len(preferred & courses) + sum(
            any(matches_interest(section, interest) for section in candidate.sections) for interest in interests
        )
        components = {
            "graduation_progress": min(1, gained / min(remaining, request.profile.max_credits)) if remaining else None,
            "preference_match": preference_hits / preference_count if preference_count else None,
            "instructor_fit": sum(section_fit) / len(section_fit) if section_fit else None,
            "workload_balance": workload,
        }
        if not section_fit:
            rationale.append("Instructor fit could not be scored from available evidence.")
        weights = {"graduation_progress": .35, "preference_match": .30,
                   "instructor_fit": .20, "workload_balance": .15}
        # Unavailable evidence remains null. Its weight contributes to neither side of the average.
        active = [(weights[name], value) for name, value in components.items() if value is not None]
        score = sum(weight * value for weight, value in active) / sum(weight for weight, _ in active) if active else 0.0
        return ScoredCandidate(candidate=candidate, instructor_context=evidence, score=score,
                               components=components, citations=list(citations.values()), rationale=rationale,
                               instructor_coverage=len(section_fit) / len(candidate.sections))

    def choose(self, valid, contexts, request, snapshot, previous=()):
        old_courses = {s.course_id for s in previous}
        old_sections = {s.id for s in previous}

        def key(result):
            candidate = result.candidate
            if not previous:
                return 0, 0, -result.score, candidate.id
            courses = {s.course_id for s in candidate.sections}
            sections = {s.id for s in candidate.sections}
            return len(old_courses ^ courses), len(old_sections ^ sections), -result.score, candidate.id

        with span("tool", "Score and compare feasible candidates") as details:
            scored = [self.score(candidate, contexts[candidate.id], request, snapshot) for candidate in valid]
            winner = min(scored, key=key)
            details["scores"] = [
                {"candidate_id": item.candidate.id, "score": round(item.score, 4),
                 "components": item.components, "rank_key": key(item)[:3]}
                for item in scored
            ]
            details["winner"] = winner.candidate.id
            return winner


class PlanningWorkflow:
    def __init__(self):
        self.preferences = PreferencesAgent()
        self.scheduling = SchedulingAgent()
        self.validator = Validator()
        self.teacher = TeacherAgent()
        self.evaluation = EvaluationAgent()

    def run(self, request: PlanInput, snapshot: TermSnapshot, previous=()):
        prepared = self.prepare(request, snapshot, previous)
        if isinstance(prepared, Blocked):
            return prepared
        return self.finish(request, snapshot, prepared, previous)

    def prepare(self, request, snapshot, previous=()):
        if (request.term, request.profile.major) != (snapshot.term, snapshot.major):
            return Blocked(codes=["SNAPSHOT_UNAVAILABLE"], message="This major and term have no available snapshot.")
        with span("agent", "Preferences Agent", context={
            "term": request.term, "major": request.profile.major, "snapshot_id": snapshot.id,
            "profile_fields_present": sorted(request.profile.model_fields_set),
            "requirement_ids": [rule.source.id for rule in snapshot.requirements],
        }), span("skill", "Prioritize courses and requirements") as details:
            groups = self.preferences.order(request, snapshot)
            details["course_groups"] = len(groups)
        with span("agent", "Scheduling Agent", context={
            "snapshot_id": snapshot.id, "course_groups": len(groups),
            "availability_block_count": len(request.busy_blocks), "repair": bool(previous),
        }):
            if not snapshot.demo:
                with span("tool", "Find open, eligible sections") as details:
                    completed = {" ".join(code.upper().split()) for code in request.profile.completed_courses}
                    original = sum(map(len, groups))
                    groups = [
                        [s for s in group if s.course_id not in completed and s.status == "open"
                         and s.meetings is not None and s.prerequisites is not None
                         and (not s.prerequisites or any(set(option) <= completed for option in s.prerequisites))]
                        for group in groups
                    ]
                    groups = [group for group in groups if group]
                    details.update(eligible_sections=sum(map(len, groups)), source_sections=original)
            with span("tool", "Generate bounded section combinations") as details:
                candidates, limited = self.scheduling.generate(groups, request, previous=previous)
                details.update(candidate_ids=[c.id for c in candidates], search_limited=limited)
        with span("validator", "Validator", context={"candidate_ids": [c.id for c in candidates]}), span(
            "tool", "Check hard schedule constraints",
            context={"checks": ["prerequisites", "credits", "section status", "linked sections", "overlaps", "availability"]},
        ) as details:
            valid, rejected = self.validator.filter(candidates, request, snapshot)
            details.update(accepted_ids=[c.id for c in valid],
                           rejected=[item.model_dump() for item in rejected])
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
        return candidates, valid, limited

    def finish(self, request, snapshot, prepared, previous=()):
        candidates, valid, limited = prepared
        with span("agent", "Teacher Agent", context={"candidate_ids": [c.id for c in valid]}), span("tool", "Attach snapshot review evidence") as details:
            contexts = self.teacher.enrich(valid, snapshot)
            details["coverage"] = {
                id_: [review.source.id for item in evidence for review in item.reviews]
                for id_, evidence in contexts.items()
            }
        with span("agent", "Evaluation Agent", context={"candidate_ids": [c.id for c in valid]}), span("skill", "Select best feasible schedule"):
            winner = self.evaluation.choose(valid, contexts, request, snapshot, previous)
        return ScheduleResult(plan_id=uuid4(), snapshot_id=snapshot.id, source_as_of=snapshot.as_of,
                              demo=snapshot.demo, warnings=snapshot.warnings, generated_count=len(candidates),
                              validated_count=len(valid), search_limited=limited, recommended=winner)
