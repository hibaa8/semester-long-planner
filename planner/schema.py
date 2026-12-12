from datetime import date, datetime, time
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Interval(StrictModel):
    start: datetime
    end: datetime
    location: str | None = None

    @model_validator(mode="after")
    def check_range(self):
        if self.start.utcoffset() is None or self.end.utcoffset() is None:
            raise ValueError("Meeting and busy times require a UTC offset.")
        if self.start >= self.end:
            raise ValueError("End must be after start.")
        return self

    def overlaps(self, other: "Interval") -> bool:
        return self.start < other.end and other.start < self.end


Code = Annotated[str, Field(min_length=1, max_length=50)]
ShortText = Annotated[str, Field(min_length=1, max_length=160)]


WorkflowPreference = Literal["projects", "labs", "problem_sets", "exams", "writing", "discussion"]
WorkloadPreference = Literal["light", "balanced", "challenging"]


class Profile(StrictModel):
    major: Code
    year: int = Field(ge=1, le=8)
    completed_courses: list[Code] = Field(max_length=200)
    graduation_term: Code
    min_credits: float = Field(gt=0, le=40)
    max_credits: float = Field(gt=0, le=40)
    interests: list[ShortText] = Field(default_factory=list, max_length=20)
    goals: list[ShortText] = Field(default_factory=list, max_length=20)
    preferred_courses: list[Code] = Field(default_factory=list, max_length=40)
    preferred_instructors: list[ShortText] = Field(default_factory=list, max_length=10)
    preferred_teaching_styles: list[ShortText] = Field(default_factory=list, max_length=10)
    # Accept older saved profiles while omitting this retired setting from new output.
    preferred_workflow: WorkflowPreference | None = Field(default=None, exclude=True)
    preferred_workload: WorkloadPreference | None = None
    excluded_courses: list[Code] = Field(default_factory=list, max_length=40)
    excluded_instructors: list[ShortText] = Field(default_factory=list, max_length=10)
    earliest_start: time | None = None
    latest_end: time | None = None
    avoid_weekdays: list[Annotated[int, Field(ge=0, le=6)]] = Field(default_factory=list, max_length=7)
    course_count: int | None = Field(default=None, ge=1, le=10)

    @model_validator(mode="after")
    def credit_range(self):
        if self.min_credits > self.max_credits:
            raise ValueError("Minimum credits must not exceed maximum credits.")
        if self.earliest_start and self.latest_end and self.earliest_start.replace(tzinfo=None) >= self.latest_end.replace(tzinfo=None):
            raise ValueError("The start of the meeting window must be before its end.")
        return self


class PlanInput(StrictModel):
    term: Code
    profile: Profile
    busy_blocks: list[Interval] = Field(default_factory=list, max_length=500)
    workload_target: int | None = Field(default=None, ge=0, le=12)
    google_calendar_ids: list[Annotated[str, Field(min_length=1, max_length=255)]] = Field(default_factory=list, max_length=10)


class ProfileSettings(StrictModel):
    school: ShortText
    major: ShortText
    term: Annotated[str, Field(pattern=r"^20\d{2}-(spring|summer|fall)$")]
    graduation_term: Annotated[str, Field(pattern=r"^20\d{2}-(spring|summer|fall)$")]
    year: int = Field(ge=1, le=8)
    max_credits: float = Field(ge=12, le=21)
    interests: list[ShortText] = Field(default_factory=list, max_length=20)
    # Accept older saved profiles while omitting this retired setting from new output.
    preferred_workflow: WorkflowPreference | None = Field(default=None, exclude=True)
    preferred_workload: WorkloadPreference | None = None
    completed_course_codes: list[Code] = Field(default_factory=list, max_length=200)
    preferred_courses: list[Code] | None = Field(default=None, max_length=40)
    preferred_instructors: list[ShortText] | None = Field(default=None, max_length=10)
    earliest_start: time | None = None
    latest_end: time | None = None

    @model_validator(mode="after")
    def meeting_window(self):
        if self.earliest_start and self.latest_end and self.earliest_start.replace(tzinfo=None) >= self.latest_end.replace(tzinfo=None):
            raise ValueError("The start of the meeting window must be before its end.")
        return self

    def to_plan_input(self) -> PlanInput | None:
        school = "".join(self.school.casefold().split())
        major = "".join(self.major.casefold().split())
        seas = school in {"seas", "columbiaengineering", "engineering", "schoolofengineeringandappliedscience",
                          "fufoundationschoolofengineeringandappliedscience"}
        cs = major in {"computerscience", "cs", "seas-cs-bs", "computersciencebs", "computerscience(b.s.)"}
        mece = major in {"mechanicalengineering", "mece", "seas-mece-bs"}
        eee = major in {"earthandenvironmentalengineering", "earthenvironmentalengineering", "eee", "seas-eee-bs"}
        college = school in {"cc", "columbiacollege"}
        gs = school in {"gs", "generalstudies", "schoolofgeneralstudies", "columbiageneralstudies"}
        arts_school = "GS" if gs else "CC"
        code = ("SEAS-CS-BS" if seas and cs else
                "SEAS-EEE-BS" if seas and eee else
                "SEAS-MECE-BS" if seas and mece else
                f"{arts_school}-CS-BA" if (college or gs) and (cs or major == f"{arts_school.lower()}-cs-ba") else
                f"{arts_school}-PSYC-BA" if (college or gs) and major in {
                    "psychology", "psyc", f"{arts_school.lower()}-psyc-ba"} else
                f"{arts_school}-POLS-BA" if (college or gs) and major in {
                    "politicalscience", "polisci", "pols", f"{arts_school.lower()}-pols-ba"} else None)
        if code is None:
            return None
        return PlanInput(term=self.term, profile=Profile(
            major=code, year=self.year, graduation_term=self.graduation_term,
            min_credits=12, max_credits=min(self.max_credits, 18) if (college or gs) else self.max_credits,
            interests=self.interests,
            preferred_workload=self.preferred_workload,
            preferred_courses=self.preferred_courses or [],
            preferred_instructors=self.preferred_instructors or [],
            earliest_start=self.earliest_start, latest_end=self.latest_end,
            completed_courses=list(dict.fromkeys(" ".join(code.upper().split()) for code in self.completed_course_codes)),
        ))


class TranscriptCourse(StrictModel):
    code: Code
    title: ShortText | None = None
    status: Literal["completed", "not_completed", "review"]


class TranscriptImport(StrictModel):
    method: Literal["pdf_text", "pdf_ocr", "image_ocr"]
    courses: list[TranscriptCourse]
    warning: str | None = None


class Citation(StrictModel):
    id: str
    kind: Literal["section", "requirement", "review", "policy"]
    title: str
    url: str | None = None


class Section(StrictModel):
    id: str
    course_id: str
    title: str
    credits: float = Field(ge=0, le=40)
    status: Literal["open", "closed", "unknown"]
    meetings: list[Interval] | None
    linked_section_ids: list[str] = Field(default_factory=list)
    # An OR of AND groups. Empty means no prerequisite; null means unknown.
    prerequisites: list[list[str]] | None
    topics: list[str] = Field(default_factory=list)
    catalog_terms: list[str] = Field(default_factory=list)
    catalog_expectations: list[str] = Field(default_factory=list)
    description: str = ""
    instructor: str | None = None
    enrolled: int | None = Field(default=None, ge=0)
    capacity: int | None = Field(default=None, gt=0)
    source: Citation


class Requirement(StrictModel):
    source: Citation
    courses: list[str]
    count: int = Field(gt=0)


class Review(StrictModel):
    source: Citation
    section_id: str
    fit: float | None = Field(default=None, ge=0, le=1)
    heavy: bool | None = None
    summary: str
    workload: str | None = None
    teaching_styles: list[str] = Field(default_factory=list)
    coursework: list[WorkflowPreference] = Field(default_factory=list, exclude=True)
    provider_instructor_id: int | None = None
    provider_instructor_name: str | None = None
    provider_course_id: int | None = None
    provider_course_code: str | None = None
    provider_published_on: date | None = None


class PolicyRecord(StrictModel):
    source: Citation
    topics: list[str]
    text: str


class TermSnapshot(StrictModel):
    id: str
    term: str
    major: str
    as_of: datetime
    demo: bool
    sections: list[Section]
    requirements: list[Requirement]
    reviews: list[Review] = Field(default_factory=list)
    policies: list[PolicyRecord] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class Candidate(StrictModel):
    id: str
    sections: list[Section]
    credits: float


class Rejection(StrictModel):
    candidate_id: str
    codes: list[str]
    candidate: Candidate | None = None


class ReviewContext(StrictModel):
    section_id: str
    reviews: list[Review]


class ScoredCandidate(StrictModel):
    candidate: Candidate
    instructor_context: list[ReviewContext]
    score: float
    components: dict[str, float | None]
    citations: list[Citation]
    rationale: list[str]
    instructor_coverage: float = Field(ge=0, le=1)
    ranking_reason: str | None = None


class ScheduleResult(StrictModel):
    type: Literal["schedule_result"] = "schedule_result"
    plan_id: UUID
    snapshot_id: str
    source_as_of: datetime
    scoring_version: str = "columbia-rubric-v2"
    warnings: list[str] = Field(default_factory=list)
    demo: bool
    recommended: ScoredCandidate
    alternatives: list[ScoredCandidate] = Field(default_factory=list)
    rejected: list[Rejection] = Field(default_factory=list)
    rubric: dict[str, float] = Field(default_factory=dict)
    load_guidance: str | None = None
    major_fit_note: str | None = None
    revision_note: str | None = None
    generated_count: int
    validated_count: int
    search_limited: bool


class Blocked(StrictModel):
    type: Literal["blocked"] = "blocked"
    snapshot_id: str | None = None
    codes: list[str]
    message: str
    rejections: list[Rejection] = Field(default_factory=list)
    search_limited: bool = False
    suggested_change: str | None = None


class CourseSuggestion(StrictModel):
    sections: list[Section]
    fit_reason: str | None = None
    review_summary: str | None = None
    review_source: Citation | None = None


class ScheduleDraft(StrictModel):
    term: Code
    revision: int = Field(default=0, ge=0)
    sections: list[Section] = Field(default_factory=list)

    def candidate(self):
        return Candidate(id=f"manual-{self.revision}", sections=self.sections,
                         credits=sum(section.credits for section in self.sections))


class DraftRevision(StrictModel):
    term: Code
    expected_revision: int = Field(ge=0)


class DraftChange(DraftRevision):
    action: Literal["add", "remove"]
    section_id: Annotated[str, Field(min_length=1, max_length=100)]


class DraftOptions(StrictModel):
    term: Code
    revision: int
    options: list[CourseSuggestion]
    calendar_unavailable: bool = False


class EmailContent(StrictModel):
    subject: str = Field(min_length=1, max_length=180, pattern=r"^[^\r\n]+$")
    body: str = Field(min_length=1, max_length=4000)


class Message(StrictModel):
    type: Literal["message"] = "message"
    message: str
    citations: list[Citation] = Field(default_factory=list)
    course_suggestions: list[CourseSuggestion] = Field(default_factory=list)
    can_propose_addition: bool = True
    replacement_course: str | None = None
    email_draft_id: UUID | None = None
    show_email_composer: bool = False
    email_example: EmailContent | None = None
    email_purpose: str | None = None
    email_to: str | None = None
    email_context: "EmailContext | None" = None
    calendar_plan_id: UUID | None = None
    calendar_remove_course: str | None = None
    show_saved_schedule: bool = False


class NeedsInput(StrictModel):
    type: Literal["needs_input"] = "needs_input"
    fields: list[str]
    message: str


class ChatInput(StrictModel):
    message: str = Field(min_length=1, max_length=4000)
    client_message_id: UUID
    conversation_id: UUID | None = None
    plan_input: PlanInput | None = None


class ChatResult(StrictModel):
    conversation_id: UUID
    message_id: UUID
    result: Message | NeedsInput | ScheduleResult | Blocked
    follow_up: Message | None = None


class Selection(StrictModel):
    candidate_id: str
    expected_revision: int = Field(ge=0)
    idempotency_key: UUID


class PlanView(StrictModel):
    plan: ScheduleResult
    revision: int
    term: str | None = None
    selected_candidate_id: str | None = None
    pending_repair: ScheduleResult | None = None
    calendar_cleanup: dict[str, int] | None = None


class RepairInput(StrictModel):
    expected_revision: int = Field(ge=0)
    unavailable_section_ids: list[Code] = Field(default_factory=list, max_length=100)
    new_busy_blocks: list[Interval] = Field(default_factory=list, max_length=100)


class SemesterEvent(StrictModel):
    idempotency_key: UUID
    kind: Literal["office_hours", "deadline", "feedback", "email_draft"]
    title: ShortText
    details: str = Field(max_length=4000)
    when: Interval | None = None
    plan_id: UUID | None = None


class SemesterUpdate(StrictModel):
    type: Literal["semester_update"] = "semester_update"
    id: UUID
    event: SemesterEvent
    conflicting_section_ids: list[str]
    message: str


class EmailContext(StrictModel):
    course_id: str = Field(min_length=1, max_length=50)
    title: str = Field(min_length=1, max_length=160)
    instructor: str | None = Field(default=None, max_length=160)
    action: Literal["drop"] | None = None


class EmailRequest(StrictModel):
    to: list[Annotated[str, Field(pattern=r"^[^\s<>,@]+@[^\s<>,@]+\.[^\s<>,@]+$", max_length=254)]] = Field(
        min_length=1, max_length=10
    )
    purpose: str | None = Field(default=None, min_length=1, max_length=1200)
    context: EmailContext | None = None
    content: EmailContent | None = None


class EmailDraft(StrictModel):
    id: UUID
    to: list[str]
    content: EmailContent
    approval_digest: str
    status: Literal["draft", "sending", "sent", "delivery_unknown"] = "draft"
    provider_id: str | None = None
    send_error: Literal["api_disabled", "permission_denied", "rate_limited", "rejected"] | None = None


class EmailApproval(StrictModel):
    approval_digest: str = Field(pattern=r"^[a-f0-9]{64}$")


class CalendarExportApproval(EmailApproval):
    event_ids: list[Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]] | None = Field(default=None, max_length=12)
    apply_removals: bool = False
