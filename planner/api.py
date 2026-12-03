import logging
import os
from hashlib import sha256
from pathlib import Path
from secrets import compare_digest
from types import SimpleNamespace
from typing import Annotated, Literal
from uuid import UUID, uuid4

import httpx
import psycopg2
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Security
from starlette.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .calendar import CalendarUnavailable, GoogleCalendar, GoogleOAuth
from .catalog import CatalogDatabase, TERM_PATTERN, filter_rows
from .directory import directory_rows
from .config import DEFAULT_DB, DEFAULT_TRACE_DIR, load_settings
from .chat import ChatRouter, PreferencesIntake, SemesterAgent
from .fixture import demo_snapshot
from .mail import draft_email, send_approved
from .schema import (
    Blocked, ChatInput, ChatResult, EmailApproval, EmailDraft, EmailRequest, Message, PlanInput, PlanView, ProfileSettings, RepairInput,
    ScheduleResult, Selection, SemesterEvent, SemesterUpdate, TermSnapshot, TranscriptImport,
)
from .registration import POLICY_RECORDS, REGISTRATION
from .sources import LivePlanner, TERM_DATES, course_code, fetch_reviews
from .storage import Conversation, PlanRecord, SQLiteStore
from .transcripts import MAX_TRANSCRIPT_BYTES, TranscriptError, import_transcript
from .tracing import RunTrace, active_trace, span, write_trace
from .workflow import PlanningWorkflow


logger = logging.getLogger(__name__)
bearer = HTTPBearer(auto_error=False)


async def identity(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
) -> UUID:
    if credentials is None:
        raise HTTPException(401, "A Supabase access token is required.", {"WWW-Authenticate": "Bearer"})
    project = request.app.state.supabase_url
    key = request.app.state.supabase_key
    if not project or not key:
        raise HTTPException(503, "Authentication is not configured.")
    try:
        async with httpx.AsyncClient(timeout=4, follow_redirects=False) as client:
            response = await client.get(f"{project}/auth/v1/user", headers={
                "Authorization": f"Bearer {credentials.credentials}", "apikey": key,
            })
    except httpx.RequestError as exc:
        raise HTTPException(503, "Authentication service unavailable.") from exc
    if response.status_code in {400, 401, 403}:
        raise HTTPException(401, "Invalid session.", {"WWW-Authenticate": "Bearer"})
    if response.status_code != 200:
        raise HTTPException(503, "Authentication service unavailable.")
    try:
        data = response.json()
        if data.get("is_anonymous") or data.get("role") != "authenticated":
            raise ValueError("Authenticated users only")
        return UUID(data["id"])
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise HTTPException(401, "Invalid session.", {"WWW-Authenticate": "Bearer"}) from exc


def create_app(snapshot: TermSnapshot | None = None, router: ChatRouter | None = None,
               db_path: str | Path = ":memory:", trace_dir: str | Path | None = None, live: bool = False) -> FastAPI:
    api = FastAPI(title="Semester Planner", version="0.1.0")
    api.state.supabase_url = os.getenv("SUPABASE_URL", "").rstrip("/")
    api.state.supabase_key = os.getenv("SUPABASE_PUBLISHABLE_KEY")
    origins = [value.strip() for value in os.getenv("PLANNER_CORS_ORIGINS", "").split(",") if value.strip()]
    if origins:
        api.add_middleware(CORSMiddleware, allow_origins=origins,
                           allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Authorization", "Content-Type", "X-Catalog-Refresh-Token"],
                           expose_headers=["X-Planner-Run-ID"])

    snapshot_path = os.getenv("PLANNER_SNAPSHOT_FILE")
    if snapshot is None and snapshot_path:
        snapshot = TermSnapshot.model_validate_json(Path(snapshot_path).read_text())
    use_live = live and snapshot is None
    snapshot = snapshot or demo_snapshot()
    if use_live:
        snapshot = snapshot.model_copy(update={
            "policies": [record for record in snapshot.policies if record.source.url] + POLICY_RECORDS,
        })
    router = router or ChatRouter()
    workflow, intake, semester = PlanningWorkflow(), PreferencesIntake(), SemesterAgent()
    store = api.state.store = SQLiteStore(db_path)
    calendar = GoogleCalendar(store)
    gmail = GoogleOAuth(store, service="gmail")
    async def traced_identity(user: Annotated[UUID, Depends(identity)]) -> UUID:
        trace = active_trace.get()
        if trace is not None:
            trace.owner = user
        return user

    Student = Annotated[UUID, Depends(traced_identity)]
    catalog_dsn = os.getenv("PLANNER_CATALOG_DATABASE_URL")
    catalog = CatalogDatabase(catalog_dsn) if catalog_dsn else None

    async def stored_rows(term):
        if catalog is None:
            return [], None
        try:
            return await run_in_threadpool(catalog.latest_rows, term)
        except psycopg2.Error:
            logger.warning("Stored catalog is temporarily unavailable.")
            return [], None

    live_planner = LivePlanner(workflow, snapshot.policies, stored=stored_rows if catalog else None) if use_live else None

    def plan_for(user, plan_id):
        record = store.get("plans", user, plan_id)
        if record is None:
            raise HTTPException(404, "Plan not found.")
        return record

    async def inputs_with_availability(user, inputs):
        if not inputs.google_calendar_ids:
            return inputs
        blocks = await calendar.busy(user, inputs.term, list(dict.fromkeys(inputs.google_calendar_ids)))
        return inputs.model_copy(update={"busy_blocks": [*inputs.busy_blocks, *blocks]})

    async def build_plan(user, inputs):
        try:
            effective = await inputs_with_availability(user, inputs)
        except CalendarUnavailable as exc:
            return Blocked(codes=["CALENDAR_UNAVAILABLE"], message=str(exc)), None
        if live_planner:
            return await live_planner.plan(effective)
        return workflow.run(effective, snapshot), snapshot

    def persist_plan(user, inputs, result, source):
        if isinstance(result, ScheduleResult):
            store.put("plans", user, result.plan_id, PlanRecord(result=result, inputs=inputs, snapshot=source))
        return result

    @api.get("/v1/calendar/connect")
    async def connect_calendar(user: Student):
        try:
            return {"authorization_url": calendar.connect(user)}
        except CalendarUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc

    @api.get("/v1/calendar/callback")
    async def calendar_callback(state: str, code: str | None = None):
        try:
            await calendar.callback(state, code)
        except CalendarUnavailable as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"connected": True}

    @api.delete("/v1/calendar/connection")
    async def disconnect_calendar(user: Student):
        store.delete("calendar_connections", user, "calendar")
        return {"connected": False}

    @api.get("/v1/gmail/connect")
    async def connect_gmail(user: Student):
        try:
            return {"authorization_url": gmail.connect(user)}
        except CalendarUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc

    @api.get("/v1/gmail/callback")
    async def gmail_callback(state: str, code: str | None = None):
        try:
            await gmail.callback(state, code)
        except CalendarUnavailable as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"connected": True}

    @api.delete("/v1/gmail/connection")
    async def disconnect_gmail(user: Student):
        store.delete("calendar_connections", user, "gmail")
        return {"connected": False}

    @api.post("/v1/email-drafts")
    async def create_email(body: EmailRequest, user: Student) -> EmailDraft:
        if not router.model:
            raise HTTPException(503, "Configure OpenAI to generate email drafts.")
        try:
            draft = await draft_email(router.model, body)
        except Exception as exc:
            logger.warning("Email drafting unavailable (%s)", type(exc).__name__)
            raise HTTPException(503, "Email drafting is temporarily unavailable.") from exc
        store.put("email_drafts", user, draft.id, draft)
        return draft

    @api.get("/v1/email-drafts/{draft_id}")
    async def get_email(draft_id: UUID, user: Student) -> EmailDraft:
        draft = store.get("email_drafts", user, draft_id)
        if draft is None:
            raise HTTPException(404, "Email draft not found.")
        return draft

    @api.post("/v1/email-drafts/{draft_id}/approve")
    async def approve_email(draft_id: UUID, body: EmailApproval, user: Student) -> EmailDraft:
        draft = await get_email(draft_id, user)
        if draft.approval_digest != body.approval_digest:
            raise HTTPException(409, "Review and approve the exact current draft.")
        if draft.status != "draft":
            return draft
        async with httpx.AsyncClient(timeout=8) as client:
            try:
                token = await gmail.access_token(client, user)
            except Exception as exc:
                raise HTTPException(409, "Connect or reconnect Gmail before approving.") from exc
            with store.transaction():
                draft = await get_email(draft_id, user)
                if draft.status != "draft":
                    return draft
                if draft.approval_digest != body.approval_digest:
                    raise HTTPException(409, "Review and approve the exact current draft.")
                draft.status = "sending"
                store.put("email_drafts", user, draft.id, draft)
            try:
                draft.provider_id = await send_approved(client, token, draft)
                draft.status = "sent"
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                draft.status = "delivery_unknown"
            finally:
                store.put("email_drafts", user, draft.id, draft)
        return draft

    @api.get("/v1/registration/{term}")
    async def registration_dates(term: str):
        dates = REGISTRATION.get(term)
        if dates is None:
            raise HTTPException(404, "No verified registration dates for this term.")
        return dates

    @api.get("/v1/traces")
    async def list_traces(user: Student):
        return [
            {key: report[key] for key in ("run_id", "operation", "started_at", "duration_ms", "http_status")}
            for report in store.for_owner("traces", user, limit=25)
        ]

    @api.get("/v1/traces/{run_id}")
    async def get_trace(run_id: UUID, user: Student):
        report = store.get("traces", user, run_id)
        if report is None:
            raise HTTPException(404, "Trace not found.")
        return report

    CatalogTerm = Annotated[str, Query(pattern=TERM_PATTERN)]

    @api.get("/v1/catalog/courses")
    async def catalog_courses(
        user: Student, term: CatalogTerm,
        source: Literal["auto", "live", "backup", "stored"] = "auto",
        q: Annotated[str, Query(max_length=80)] = "",
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        offset: Annotated[int, Query(ge=0)] = 0,
    ):
        async with httpx.AsyncClient(timeout=8) as client:
            rows, used, observed = await directory_rows(client, term, source=source, stored=stored_rows)
        if not rows:
            detail = ("Columbia did not return live Course Directory JSON. Try source=backup or source=auto."
                      if source == "live" else "No Directory snapshot is available for this term and source.")
            raise HTTPException(502 if source == "live" else 404, detail)
        try:
            total, sections = await run_in_threadpool(filter_rows, rows, q, limit, offset)
        except ValueError as exc:
            raise HTTPException(502, "The Directory returned malformed section data.") from exc
        return {"term": term, "source": used, "observed_at": observed, "total": total,
                "limit": limit, "offset": offset, "sections": sections}

    def require_catalog_writer(request):
        token = os.getenv("PLANNER_CATALOG_REFRESH_TOKEN")
        supplied = request.headers.get("X-Catalog-Refresh-Token", "")
        if not token or not compare_digest(token.encode(), supplied.encode()):
            raise HTTPException(403, "Catalog refresh is limited to the catalog operator.")
        if catalog is None:
            raise HTTPException(503, "Configure the server-side catalog database first.")

    @api.post("/v1/catalog/courses/refresh")
    async def refresh_courses(request: Request, user: Student, term: CatalogTerm,
                              source: Literal["auto", "live", "backup"] = "auto"):
        require_catalog_writer(request)
        async with httpx.AsyncClient(timeout=12) as client:
            rows, used, observed = await directory_rows(client, term, source=source)
        if not rows or observed is None:
            raise HTTPException(502, "No Directory data is available to refresh.")
        try:
            imported = await run_in_threadpool(catalog.import_term, term, rows, used, observed)
        except (psycopg2.Error, ValueError) as exc:
            raise HTTPException(503, "Catalog import could not complete.") from exc
        if live_planner:
            live_planner.snapshots.pop((term, "SEAS-CS-BS"), None)
        return imported

    async def reviews_for(code, instructor):
        canonical = course_code(code)
        if not canonical or canonical.replace(" ", "") != code.upper().replace(" ", ""):
            raise HTTPException(422, "Supply an exact course code such as COMS W1004.")
        section = SimpleNamespace(id=canonical, course_id=canonical, instructor=instructor)
        async with httpx.AsyncClient(timeout=8) as client:
            reviews, warnings = await fetch_reviews(client, [section], per_pair_limit=20)
        return canonical, reviews, warnings

    @api.get("/v1/catalog/reviews")
    async def catalog_reviews(user: Student, course: Annotated[str, Query(max_length=30)],
                              instructor: Annotated[str, Query(min_length=2, max_length=120)]):
        code, reviews, warnings = await reviews_for(course, instructor)
        return {"course_code": code, "reviews": reviews, "warnings": warnings}

    @api.post("/v1/catalog/reviews/refresh")
    async def refresh_reviews(request: Request, user: Student, course: Annotated[str, Query(max_length=30)],
                              instructor: Annotated[str, Query(min_length=2, max_length=120)]):
        require_catalog_writer(request)
        code, reviews, warnings = await reviews_for(course, instructor)
        if warnings and not reviews:
            raise HTTPException(502, "CULPA could not be reached for this course and instructor.")
        try:
            saved = await run_in_threadpool(catalog.store_reviews, reviews)
        except psycopg2.Error as exc:
            raise HTTPException(503, "Review import could not complete.") from exc
        return {"course_code": code, "stored": saved, "warnings": warnings}

    @api.get("/v1/profile")
    async def read_profile(user: Student) -> ProfileSettings | None:
        return store.get("profiles", user, "planning")

    @api.put("/v1/profile")
    async def save_profile(body: ProfileSettings, user: Student) -> ProfileSettings:
        store.put("profiles", user, "planning", body)
        return body

    @api.post("/v1/transcripts/extract")
    async def extract_transcript(request: Request, user: Student) -> TranscriptImport:
        document = bytearray()
        async for chunk in request.stream():
            if len(document) + len(chunk) > MAX_TRANSCRIPT_BYTES:
                raise HTTPException(413, "Upload one transcript up to 12 MB.")
            document.extend(chunk)
        try:
            return await run_in_threadpool(import_transcript, bytes(document))
        except TranscriptError as exc:
            raise HTTPException(422, str(exc)) from None

    @api.get("/health")
    async def health():
        return {"status": "ok", "demo_snapshot": snapshot.demo and not use_live, "live_catalog": use_live,
                "planning_terms": list(TERM_DATES) if use_live else [snapshot.term]}

    @api.post("/v1/plans")
    async def create_plan(body: PlanInput, user: Student) -> ScheduleResult | Blocked:
        result, source = await build_plan(user, body)
        return persist_plan(user, body, result, source)

    @api.get("/v1/plans/{plan_id}")
    async def get_plan(plan_id: UUID, user: Student) -> PlanView:
        return plan_for(user, plan_id).view()

    @api.post("/v1/plans/{plan_id}/repair")
    async def repair(plan_id: UUID, body: RepairInput, user: Student) -> PlanView | Blocked:
        initial = plan_for(user, plan_id)
        if body.expected_revision != initial.revision:
            raise HTTPException(409, "Reload the selected plan before proposing a repair.")
        try:
            effective = await inputs_with_availability(user, initial.inputs)
        except CalendarUnavailable as exc:
            return Blocked(codes=["CALENDAR_UNAVAILABLE"], message=str(exc))
        if initial.selected is None:
            raise HTTPException(409, "Select the current plan before proposing a repair.")
        if not body.unavailable_section_ids and not body.new_busy_blocks:
            raise HTTPException(422, "Supply a section change or new busy block.")
        known_ids = {s.id for s in initial.snapshot.sections}
        if not set(body.unavailable_section_ids) <= known_ids:
            raise HTTPException(422, "Unknown section in the current snapshot.")
        blocks = initial.inputs.busy_blocks + body.new_busy_blocks
        if len(blocks) > 500:
            raise HTTPException(422, "A plan supports up to 500 busy blocks.")
        adjusted_inputs = initial.inputs.model_copy(update={"busy_blocks": blocks})
        excluded = set(body.unavailable_section_ids)
        revision_hash = sha256(
            (initial.snapshot.id + "\n" + "\n".join(sorted(excluded))).encode()
        ).hexdigest()[:12]
        adjusted_snapshot = initial.snapshot.model_copy(update={
            "id": f"{initial.snapshot.id}:{revision_hash}" if excluded else initial.snapshot.id,
            "sections": [
            s.model_copy(update={"status": "closed"}) if s.id in excluded else s
            for s in initial.snapshot.sections
            ],
        })
        effective = effective.model_copy(update={"busy_blocks": [*effective.busy_blocks, *body.new_busy_blocks]})
        previous = initial.selected.recommended.candidate.sections
        if live_planner and not adjusted_snapshot.demo:
            result, adjusted_snapshot = await live_planner.plan(effective, adjusted_snapshot, previous)
        else:
            result = workflow.run(effective, adjusted_snapshot, previous)
        with store.transaction():
            record = plan_for(user, plan_id)
            if record.revision != initial.revision:
                raise HTTPException(409, "The plan changed while computing the repair. Review the current revision.")
            if isinstance(result, Blocked):
                if record.pending is not None:
                    record.pending = None
                    record.revision += 1
                    store.put("plans", user, plan_id, record)
                return result
            result = result.model_copy(update={"plan_id": plan_id})
            record.pending = (result, adjusted_inputs, adjusted_snapshot)
            record.revision += 1
            store.put("plans", user, plan_id, record)
            return record.view()

    @api.post("/v1/plans/{plan_id}/selection")
    async def select(plan_id: UUID, body: Selection, user: Student) -> PlanView:
        initial = plan_for(user, plan_id)
        saved = initial.approvals.get(body.idempotency_key)
        if saved:
            if saved[0] != body:
                raise HTTPException(409, "Idempotency key reused with different inputs.")
            return saved[1]
        original_conditions = initial.pending[1] if initial.pending else initial.inputs
        try:
            review_inputs = await inputs_with_availability(user, original_conditions)
        except CalendarUnavailable as exc:
            raise HTTPException(409, str(exc)) from exc
        with store.transaction():
            record = plan_for(user, plan_id)
            earlier = record.approvals.get(body.idempotency_key)
            if earlier:
                previous_body, response = earlier
                if previous_body != body:
                    raise HTTPException(409, "Idempotency key reused with different inputs.")
                return response
            if record.revision != body.expected_revision or record.revision != initial.revision:
                raise HTTPException(409, "This plan changed. Review the current revision.")
            result, inputs, source = record.pending or (record.result, record.inputs, record.snapshot)
            if body.candidate_id != result.recommended.candidate.id:
                raise HTTPException(404, "Candidate not found in this plan revision.")
            with span("validator", "Revalidate schedule before approval") as details:
                codes = workflow.validator.errors(result.recommended.candidate, review_inputs, source)
                details["codes"] = codes
            if codes:
                raise HTTPException(409, "This schedule no longer passes validation.")
            record.result, record.selected, record.inputs, record.snapshot = result, result, inputs, source
            record.pending = None
            record.revision += 1
            response = record.view()
            record.approvals[body.idempotency_key] = (body, response)
            store.put("plans", user, plan_id, record)
            return response

    @api.post("/v1/semester/events")
    async def add_event(body: SemesterEvent, user: Student) -> SemesterUpdate:
        with store.transaction():
            plan = plan_for(user, body.plan_id) if body.plan_id else None
            saved = store.get("events", user, body.idempotency_key)
            if saved is not None:
                if saved.event != body:
                    raise HTTPException(409, "Idempotency key reused with different inputs.")
                return saved
            sections = plan.selected.recommended.candidate.sections if plan and plan.selected else []
            conflicts = [
                s.id for s in sections
                if body.when is not None and any(body.when.overlaps(m) for m in s.meetings or [])
            ]
            response = SemesterUpdate(id=uuid4(), event=body, conflicting_section_ids=conflicts,
                                      message="Draft saved for review." if body.kind == "email_draft"
                                      else "Semester item saved.")
            store.put("events", user, body.idempotency_key, response)
            return response

    @api.post("/v1/chat/messages")
    async def chat(body: ChatInput, user: Student) -> ChatResult:
        earlier = store.get("messages", user, body.client_message_id)
        if earlier is not None:
            return replay(body, earlier)
        conversation_id = body.conversation_id or uuid4()
        conversation = store.get("conversations", user, conversation_id)
        if body.conversation_id is not None and conversation is None:
            raise HTTPException(404, "Conversation not found.")
        conversation = conversation or Conversation()
        inputs = body.plan_input
        intent = None
        recent = None
        if inputs is None:
            with span("tool", "Find selected plan") as details:
                recent = next((plan for plan in store.for_owner("plans", user) if plan.selected), None)
                details["has_selected_plan"] = recent is not None
            try:
                intent = await router.classify(body.message, snapshot, conversation.draft,
                                               has_selected_plan=recent is not None)
            except Exception as exc:
                logger.warning("Chat classification unavailable (%s)", type(exc).__name__)
                raise HTTPException(503, "Chat is temporarily unavailable. Check the run trace and try again.") from exc

        if intent is not None:
            if intent.action == "planning":
                with span("agent", "Preferences Agent", context={"draft_fields_present": sorted(conversation.draft)}):
                    with span("tool", "Read saved planning profile") as details:
                        saved = store.get("profiles", user, "planning")
                        details["profile_found"] = saved is not None
                    if saved is not None:
                        outcome = saved.to_plan_input()
                        if outcome is None:
                            outcome = Blocked(codes=["UNSUPPORTED_PROGRAM"], message=(
                                "Your profile is saved. Schedule planning currently supports Computer Science in "
                                "Columbia Engineering (SEAS)."
                            ))
                        else:
                            with span("skill", "Use saved profile"):
                                inputs = outcome
                    else:
                        with span("skill", "Collect planning inputs", context={"required_fields": list(intake.required)}) as details:
                            conversation.draft, outcome = intake.draft(intent, conversation.draft)
                            details["missing_fields"] = getattr(outcome, "fields", [])
                        if isinstance(outcome, PlanInput):
                            inputs = outcome
            elif intent.action == "unsupported":
                outcome = Message(message="I can help with academic planning and semester logistics.")
            else:
                with span("agent", "Semester Agent", context={"has_selected_plan": recent is not None}):
                    with span("tool", "Read student semester context") as details:
                        events = store.for_owner("events", user)
                        details.update(has_selected_plan=recent is not None, semester_items=len(events))
                    with span("skill", "Give grounded semester guidance") as details:
                        outcome = semester.answer(
                            message=body.message, snapshot=snapshot,
                            profile=recent.inputs if recent else conversation.profile,
                            policy_ids=intent.policy_ids,
                            plan=recent.selected if recent else None, events=events,
                        )
                        details["citation_ids"] = [source.id for source in outcome.citations]
        if inputs is not None:
            outcome, plan_source = await build_plan(user, inputs)

        with store.transaction():
            earlier = store.get("messages", user, body.client_message_id)
            if earlier is not None:
                return replay(body, earlier)
            current = store.get("conversations", user, conversation_id)
            if current is not None and current.revision != conversation.revision:
                raise HTTPException(409, "Another message updated this conversation. Try again.")
            if inputs is not None:
                persist_plan(user, inputs, outcome, plan_source)
                if isinstance(outcome, ScheduleResult):
                    conversation.profile = inputs
                    conversation.draft = {}
            conversation.revision += 1
            store.put("conversations", user, conversation_id, conversation)
            response = ChatResult(conversation_id=conversation_id, message_id=body.client_message_id, result=outcome)
            store.put("messages", user, body.client_message_id, (body, response))
        return response

    def replay(body, earlier):
        previous, response = earlier
        if previous != body:
            raise HTTPException(409, "Message ID reused with different inputs.")
        with span("tool", "Replay saved response"):
            return response

    @api.middleware("http")
    async def trace_request(request: Request, call_next):
        path = request.url.path
        operations = {"/v1/chat/messages", "/v1/plans", "/v1/semester/events", "/v1/email-drafts"}
        operation = path if path in operations else None
        if path.startswith("/v1/plans/") and path.count("/") == 4:
            action = path.rsplit("/", 1)[-1]
            if action in {"repair", "selection"}:
                operation = "/v1/plans/{plan_id}/" + action
        if path.startswith("/v1/email-drafts/") and path.count("/") == 4 and path.endswith("/approve"):
            operation = "/v1/email-drafts/{draft_id}/approve"
        if request.method != "POST" or operation is None:
            return await call_next(request)
        trace = RunTrace(operation)
        token = active_trace.set(trace)
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            if trace.owner is not None and status not in {401, 403, 404, 422}:
                response.headers["X-Planner-Run-ID"] = trace.run_id
            return response
        finally:
            active_trace.reset(token)
            if trace.owner is not None and status not in {401, 403, 404, 422}:
                report = trace.report(status)
                store.put("traces", trace.owner, trace.run_id, report)
                if trace_dir is not None:
                    try:
                        write_trace(trace_dir, report)
                    except OSError:
                        logger.warning("Could not save trace file for run %s. The SQLite copy is available.", trace.run_id)

    return api


load_settings()
app = create_app(db_path=os.getenv("PLANNER_DB_PATH", DEFAULT_DB),
                 trace_dir=os.getenv("PLANNER_TRACE_DIR", DEFAULT_TRACE_DIR), live=True)
