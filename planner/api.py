import asyncio
import base64
import json
import logging
import os
import re
from datetime import datetime, time, timedelta, timezone
from difflib import SequenceMatcher
from hashlib import sha256
from pathlib import Path
from secrets import compare_digest, token_urlsafe
from types import SimpleNamespace
from typing import Annotated, Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import httpx
from openai import APIConnectionError, APITimeoutError, InternalServerError, RateLimitError
import psycopg2
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, Security
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .calendar import (CalendarUnavailable, GoogleCalendar, GoogleOAuth, add_schedule_events,
                       availability_message, availability_request, inspect_schedule_events,
                       remove_schedule_events, schedule_event_part, schedule_event_preview, section_events)
from .catalog import CatalogDatabase, TERM_PATTERN, filter_rows, section_payload
from .directory import bulletin_index, directory_rows, registrar_term
from .config import DEFAULT_MODEL, DEFAULT_DB, DEFAULT_TRACE_DIR, load_settings
from .assistant_research import AcademicResearchAgent, contextual_guidance, public_question, search_public
from .chat import (ANOTHER_SCHEDULE, BUSINESS_COURSE_BROWSE, CALENDAR_EXPORT, COURSE_INSTRUCTOR_OPINION,
                   COURSE_SUGGESTIONS, COURSE_SWAP, COURSE_WORKLOAD_QUESTION, CS_ADDITION, CS_COURSE_QUESTION, CS_REPLACEMENT,
                   DIVERSIFY_SCHEDULE, DROP_ACTION, DROP_WITH_EMAIL, EMAIL_DRAFT, FRESH_PLAN, INSTRUCTOR_OPINION,
                   INSTRUCTOR_QUESTION, INSTRUCTOR_REVIEW_FOLLOWUP, MANAGE_PLAN, NAMED_PROFESSOR_QUESTION, NEW_PLAN,
                   PROFESSOR_REVIEWS, PROPOSAL_REFERENCE, REGISTRATION_QUESTION, REPLACEMENT_ADVICE, REPLACEMENT_QUESTION,
                   REVISION_FIELDS, REVISION_LIST_FIELDS, SAVED_SCHEDULE, UNSPECIFIED_TERM, WORKLOAD_COMPARISON,
                   ChatRouter, CourseAssistant, PreferencesIntake, course_codes, course_discovery_topic,
                   instructor_lookup, local_schedule_changes, mentioned_courses,
                   requested_term)
from .course_load import count_courses
from .course_suggestions import addition_reason, cs_watchlist, fitting_sections, suggestion_card, suggestion_credit_cap
from .preference_evidence import same_instructor
from .comparison import ONE_SHOT_PROMPT, ONE_SHOT_VERSION, community_evidence, generate_one_shot, judge_schedules
from .fixture import demo_snapshot
from .guardrails import blocked_request, CHAT_REFUSAL, public_evidence_get
from .library_hours import library_hours_answer, library_hours_question
from .mail import GmailSendRejected, draft_email, drop_email_example, prepare_draft, send_approved
from .policy_retrieval import SCHOOLS, policy_query, policy_response, schools_in
from .programs import computer_science_subject
from .schema import (
    Blocked, CalendarExportApproval, ChatInput, ChatResult, Citation, DraftChange, DraftOptions, DraftRevision,
    EmailApproval, EmailContent, EmailContext, EmailDraft, EmailRequest, Message, NeedsInput, PlanInput, PlanView,
    ProfileSettings, RepairInput, ScheduleDraft, ScheduleResult, Selection, SemesterEvent, SemesterUpdate, TermSnapshot, TranscriptImport,
)
from .registration import POLICY_RECORDS, REGISTRATION, registration_answer
from .review_summary import summarize_reviews
from .sources import (LivePlanner, SourceUnavailable, TERM_DATES, bulletin_sections, course_code,
                      fetch_instructor_history, fetch_reviews, normalized_name, review_course_matches)
from .storage import Conversation, PlanRecord, PostgresStore, SQLiteStore
from .transcripts import MAX_TRANSCRIPT_BYTES, TranscriptError, TranscriptTimeout, import_transcript, parse_course_rows
from .tracing import RunTrace, active_trace, span, write_trace
from .workflow import PlanningWorkflow, RevisionFocus, eligible_sections, linked_bundle, requirement_assignment


logger = logging.getLogger(__name__)
bearer = HTTPBearer(auto_error=False)
GUEST_COOKIE = "__Host-planner-guest"
GUEST_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")


async def identity(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
) -> UUID | str:
    if request.app.state.guest_mode:
        token = request.cookies.get(GUEST_COOKIE, "")
        if not GUEST_TOKEN.fullmatch(token):
            raise HTTPException(401, "Open the planner to start a guest session.")
        # Use a separate namespace and keep the browser credential out of storage and traces.
        return "guest:" + sha256(token.encode()).hexdigest()
    if credentials is None:
        raise HTTPException(401, "A Supabase access token is required.", {"WWW-Authenticate": "Bearer"})
    project = request.app.state.supabase_url
    key = request.app.state.supabase_key
    if not project or not key:
        raise HTTPException(503, "Authentication is not configured.")
    if getattr(request.app.state, "require_cloud_database", False):
        raise HTTPException(503, "The signed-in planner requires a Supabase database connection.")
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
        user_id = UUID(data["id"])
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise HTTPException(401, "Invalid session.", {"WWW-Authenticate": "Bearer"}) from exc
    email = data.get("email")
    if not isinstance(email, str) or not email.lower().endswith("@columbia.edu"):
        raise HTTPException(403, "Sign in with a columbia.edu email address.")
    return user_id


def create_app(snapshot: TermSnapshot | None = None, router: ChatRouter | None = None,
               db_path: str | Path = ":memory:", trace_dir: str | Path | None = None, live: bool = False,
               cloud_students: bool = False, guest_mode: bool = False) -> FastAPI:
    if guest_mode and cloud_students:
        raise ValueError("Choose either guest sessions or signed-in student accounts.")
    api = FastAPI(title="Semester Planner", version="0.1.0")

    @api.exception_handler(psycopg2.Error)
    async def database_unavailable(request: Request, exc: psycopg2.Error):
        logger.warning("Planner database operation unavailable (%s)", type(exc).__name__)
        return JSONResponse({"detail": "Your planner data is temporarily unavailable. Try again shortly."},
                            status_code=503, headers={"Cache-Control": "private, no-store"})

    api.state.guest_mode = guest_mode
    api.state.supabase_url = os.getenv("SUPABASE_URL", "").rstrip("/")
    api.state.supabase_key = os.getenv("SUPABASE_PUBLISHABLE_KEY")
    hosted = os.getenv("VERCEL") == "1"
    transcript_limit = min(MAX_TRANSCRIPT_BYTES, 4_000_000) if hosted else MAX_TRANSCRIPT_BYTES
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
    router = ChatRouter(model="") if guest_mode else router or ChatRouter()
    baseline_model = os.getenv("PLANNER_ONE_SHOT_MODEL", "gpt-6-sol")
    comparison_model = None
    if not guest_mode:
        comparison_model = os.getenv("PLANNER_EVALUATION_MODEL") or router.model or (DEFAULT_MODEL if os.getenv("OPENAI_API_KEY") else None)
    workflow, intake, assistant, research = PlanningWorkflow(), PreferencesIntake(), CourseAssistant(), AcademicResearchAgent()
    catalog_dsn = os.getenv("PLANNER_CATALOG_DATABASE_URL")
    catalog = CatalogDatabase(catalog_dsn) if catalog_dsn else None
    if cloud_students and catalog is None:
        # Keep the app importable for local tools, but refuse unauthenticated or
        # unconfigured hosted writes at their normal identity boundary.
        api.state.require_cloud_database = True
    store = api.state.store = (
        PostgresStore(catalog) if catalog and (cloud_students or guest_mode)
        else SQLiteStore(":memory:" if cloud_students or guest_mode else db_path)
    )
    calendar = GoogleCalendar(store)
    gmail = GoogleOAuth(store, service="gmail")
    calendar_write = GoogleOAuth(store, service="calendar_write")
    async def traced_identity(user: Annotated[UUID | str, Depends(identity)]) -> UUID | str:
        trace = active_trace.get()
        if trace is not None:
            trace.owner = user
        return user

    Student = Annotated[UUID | str, Depends(traced_identity)]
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

    def selected_plan_for(user):
        plan_id = store.get("active_plan", user, "current")
        if plan_id is not None:
            record = store.get("plans", user, plan_id)
            if record is not None and record.selected is not None:
                return record
        # Schedules selected before the active-plan pointer can still be restored.
        return next((plan for plan in store.for_owner("plans", user) if plan.selected), None)

    def calendar_connected(user):
        return not guest_mode and store.get("calendar_connections", user, calendar.service) is not None

    async def inputs_with_availability(user, inputs):
        with span("skill", "Preferences · collect availability") as details:
            calendars = list(dict.fromkeys(inputs.google_calendar_ids))
            if not calendars and calendar_connected(user):
                calendars = ["primary"]
            details["calendar_requested"] = bool(calendars)
            details["manual_busy_blocks"] = len(inputs.busy_blocks)
            if not calendars:
                return inputs
            if guest_mode:
                raise CalendarUnavailable("Google Calendar connections are unavailable in guest mode.")
            blocks = await calendar.busy(user, inputs.term, calendars)
            details["calendar_busy_blocks"] = len(blocks)
            return inputs.model_copy(update={
                "google_calendar_ids": calendars,
                "busy_blocks": [*inputs.busy_blocks, *blocks],
            })

    calendar_availability_note = "Google Calendar availability was unavailable. This schedule only accounts for availability you provided in the planner."

    async def optional_calendar_availability(user, inputs):
        try:
            return await inputs_with_availability(user, inputs), False
        except CalendarUnavailable:
            with span("skill", "Continue without Google Calendar availability"):
                return inputs, True

    def update_calendar_note(result, unavailable):
        if isinstance(result, ScheduleResult):
            warnings = [warning for warning in result.warnings if warning != calendar_availability_note]
            if unavailable:
                warnings.append(calendar_availability_note)
            return result.model_copy(update={"warnings": warnings})
        return result

    async def build_plan(user, inputs):
        if any(calendar_id != "primary" for calendar_id in inputs.google_calendar_ids):
            return Blocked(
                codes=["CALENDAR_UNAVAILABLE"],
                message="Only the connected account’s primary calendar can be used for availability.",
            ), None
        effective, unavailable = await optional_calendar_availability(user, inputs)
        if live_planner:
            result, source = await live_planner.plan(effective)
        else:
            result, source = workflow.run(effective, snapshot), snapshot
        return update_calendar_note(result, unavailable), source

    def cloud_operation(operation, *args, **kwargs):
        try:
            with span("tool", "Read or persist student data in Supabase"):
                return operation(*args, **kwargs)
        except (psycopg2.Error, ValueError) as exc:
            logger.warning("Supabase student operation unavailable (%s)", type(exc).__name__)
            raise HTTPException(503, "Supabase could not read or save the schedule or profile.") from exc

    def persist_plan(user, inputs, result, source, *, drop_courses=(), drop_from=None, locked_from=None, locked=()):
        if isinstance(result, ScheduleResult):
            record = PlanRecord(result=result, inputs=inputs, snapshot=source, drop_courses=list(drop_courses),
                                drop_from=drop_from, locked_from=locked_from, locked_section_ids=sorted(locked))
            if cloud_students and isinstance(store, PostgresStore) and not result.demo:
                with store.transaction():
                    cloud_operation(catalog.save_schedule, user, inputs, result,
                                    connection=store.connection.get())
                    store.put("plans", user, result.plan_id, record)
            else:
                store.put("plans", user, result.plan_id, record)
        return result

    def back_to_app(service):
        # After Google consent, return the student to the planner instead of a raw JSON page.
        base = os.getenv("PLANNER_APP_URL", "/")
        return RedirectResponse(f"{base}{'&' if '?' in base else '?'}connected={service}", status_code=303)

    @api.get("/v1/calendar/connect")
    async def connect_calendar(user: Student):
        try:
            return {"authorization_url": calendar.connect(user)}
        except CalendarUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc

    @api.get("/v1/calendar/callback")
    async def calendar_callback(state: str, code: str | None = None):
        service = next((integration for integration in (calendar, calendar_write, gmail)
                        if integration.owns_callback_state(state)), None)
        if service is None:
            raise HTTPException(400, "Google consent expired or was not granted.")
        try:
            await service.callback(state, code)
        except CalendarUnavailable as exc:
            raise HTTPException(400, str(exc)) from exc
        return back_to_app(service.service)

    @api.delete("/v1/calendar/connection")
    async def disconnect_calendar(user: Student):
        store.delete("calendar_connections", user, "calendar")
        return {"connected": False}

    @api.get("/v1/calendar/connection")
    async def calendar_connection(response: Response, user: Student):
        response.headers["Cache-Control"] = "private, no-store"
        return {"connected": calendar_connected(user)}

    @api.get("/v1/connections")
    async def connections(response: Response, user: Student):
        response.headers["Cache-Control"] = "private, no-store"
        return {key: bool(service.configured() and store.get("calendar_connections", user, service.service))
                for key, service in (("calendar", calendar), ("calendar/write", calendar_write), ("gmail", gmail))}

    @api.get("/v1/calendar/write/connect")
    async def connect_calendar_write(user: Student):
        try:
            return {"authorization_url": calendar_write.connect(user)}
        except CalendarUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc

    @api.get("/v1/calendar/write/callback")
    async def calendar_write_callback(state: str, code: str | None = None):
        try:
            await calendar_write.callback(state, code)
        except CalendarUnavailable as exc:
            raise HTTPException(400, str(exc)) from exc
        return back_to_app("calendar_write")

    @api.delete("/v1/calendar/write/connection")
    async def disconnect_calendar_write(user: Student):
        with store.transaction():
            store.delete("calendar_connections", user, "calendar_write")
            availability = store.get("calendar_connections", user, "calendar")
            if availability and availability.get("grant_service") == "calendar_write":
                store.delete("calendar_connections", user, "calendar")
        return {"connected": False}

    def previously_dropped_sections(user, record):
        if not record or not record.selected or record.selected.demo:
            return []
        excluded = set(record.inputs.profile.excluded_courses)
        kept = {section.course_id for section in record.selected.recommended.candidate.sections}
        if not excluded - kept:
            return []
        return [
            section
            for earlier in store.for_owner("plans", user)
            if earlier.selected and not earlier.selected.demo and earlier.inputs.term == record.inputs.term
            for section in earlier.selected.recommended.candidate.sections
            if section.course_id in excluded - kept
        ]

    def calendar_preview(user, plan_id, remove_course=None):
        record = store.get("plans", user, plan_id)
        selected = record.selected if record else None
        if record is None and cloud_students and catalog:
            saved = cloud_operation(catalog.latest_selected_schedule, user)
            selected = saved if saved and saved.plan_id == plan_id else None
        if record is None and selected is None:
            raise HTTPException(404, "Plan not found.")
        if selected is None or selected.demo:
            raise HTTPException(409, "Select a verified Columbia schedule before exporting it.")
        rows = None
        if catalog and any(meeting.location is None for section in selected.recommended.candidate.sections
                           for meeting in section.meetings or []):
            term = selected.recommended.candidate.sections[0].id.partition(":")[0]
            try:
                rows, _ = cloud_operation(catalog.latest_rows, term)
            except (psycopg2.Error, ValueError):
                logger.warning("Calendar preview could not load room details from the catalog.")
        events, digest = schedule_event_preview(user, selected, rows)
        removals = {}
        active = selected_plan_for(user) if record and record.inputs.profile.excluded_courses else None
        if active and active.selected.plan_id == plan_id:
            sections = [section for section in previously_dropped_sections(user, active)
                        if not remove_course or section.course_id == remove_course]
            removals.update((event["id"], event) for event in section_events(user, sections))
        if remove_course:
            current = active or selected_plan_for(user)
            if current is None or current.selected.plan_id != plan_id:
                raise HTTPException(409, "Calendar removals must use your current schedule.")
            matching = [section for section in selected.recommended.candidate.sections if section.course_id == remove_course]
            removals.update((event["id"], event) for event in section_events(user, matching))
            if not removals:
                raise HTTPException(409, "No planner meetings were found for that course.")
            events = []
        if removals:
            digest = sha256(json.dumps({"add": events, "remove": removals}, sort_keys=True).encode()).hexdigest()
        return events, list(removals.values()), digest

    @api.get("/v1/plans/{plan_id}/calendar-export")
    async def preview_calendar(plan_id: UUID, user: Student,
                               remove_course: Annotated[str | None, Query(max_length=30)] = None,
                               inspect: bool = False):
        events, removals, digest = calendar_preview(user, plan_id, remove_course)
        connected = bool(store.get("calendar_connections", user, "calendar_write"))
        preview = {"events": events, "removals": removals, "approval_digest": digest, "calendar": "primary",
                   "connected": connected}
        if inspect and connected and events:
            try:
                states = await inspect_schedule_events(calendar_write, user, events)
            except (CalendarUnavailable, httpx.HTTPError, TimeoutError, ValueError, KeyError):
                raise HTTPException(503, "Could not check which planner meetings are already in Google Calendar.") from None
            preview["missing_event_ids"] = [event["id"] for event in events if event["id"] not in states]
            preview["already_added"] = sum(value != "cancelled" for value in states.values())
            preview["kept_removed"] = sum(value == "cancelled" for value in states.values())
        return preview

    @api.post("/v1/plans/{plan_id}/calendar-export")
    async def export_calendar(plan_id: UUID, body: CalendarExportApproval, user: Student,
                              remove_course: Annotated[str | None, Query(max_length=30)] = None,
                              part: Annotated[int | None, Query(ge=1, le=2)] = None):
        events, removals, digest = calendar_preview(user, plan_id, remove_course)
        if identity in api.dependency_overrides and not cloud_students:
            raise HTTPException(403, "Calendar writes require normal sign-in.")
        if not compare_digest(body.approval_digest, digest):
            raise HTTPException(409, "The schedule changed. Review the current meeting list.")
        batched = body.event_ids is not None
        if batched:
            wanted = set(body.event_ids)
            to_add = [event for event in events if event["id"] in wanted]
            if part or len(to_add) != len(body.event_ids):
                raise HTTPException(422, "Select distinct meetings from the approved Calendar preview.")
        else:
            to_add = schedule_event_part(events, part) if part else events

        try:
            report = {"added": 0, "already_added": 0, "failed": 0}
            if to_add:
                report = (await add_schedule_events(calendar_write, user, to_add, missing_only=True) if batched
                          else await add_schedule_events(calendar_write, user, to_add))
            remove_approved = body.apply_removals if batched else part in (None, 2)
            if removals and remove_approved and not report["failed"]:
                results = await remove_schedule_events(calendar_write, user, removals)
                report.update(removed=list(results.values()).count("removed"),
                              removal_skipped=list(results.values()).count("skipped"),
                              removal_pending=len(removals) - len(results))
            return report
        except (CalendarUnavailable, httpx.HTTPError, TimeoutError, ValueError, KeyError) as exc:
            raise HTTPException(503, "Calendar export could not finish. Recheck the preview and try the remaining meetings.") from exc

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
        return back_to_app("gmail")

    @api.delete("/v1/gmail/connection")
    async def disconnect_gmail(user: Student):
        store.delete("calendar_connections", user, "gmail")
        return {"connected": False}

    def check_request_scope(message):
        reason = blocked_request(message)
        with span("guardrail", "Check access scope") as details:
            details["decision"] = reason or "allowed"
        if reason:
            logger.info("Planner access guardrail denied request (%s).", reason)
            raise HTTPException(403, CHAT_REFUSAL)

    @api.post("/v1/email-drafts")
    async def create_email(body: EmailRequest, user: Student) -> EmailDraft:
        if (body.content is None) == (body.purpose is None):
            raise HTTPException(422, "Provide either a drafting request or the exact email text.")
        if body.content:
            draft = prepare_draft(body.to, body.content)
        else:
            check_request_scope(body.purpose)
            if not router.model:
                raise HTTPException(503, "AI drafting is unavailable. Use Write manually to prepare your email.")
            try:
                draft = await draft_email(router.model, body)
            except Exception as exc:
                logger.warning("Email drafting unavailable (%s)", type(exc).__name__)
                raise HTTPException(503, "AI drafting is temporarily unavailable. Use Write manually to prepare your email.") from exc
        check_request_scope(f"{draft.content.subject}\n{draft.content.body}")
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
        check_request_scope(f"{draft.content.subject}\n{draft.content.body}")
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
                draft.send_error = None
                store.put("email_drafts", user, draft.id, draft)
            try:
                draft.provider_id = await send_approved(client, token, draft)
                draft.status = "sent"
            except GmailSendRejected as exc:
                draft.status = "draft"
                draft.send_error = exc.reason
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
            for key in list(live_planner.snapshots):
                if key[0] == term:
                    live_planner.snapshots.pop(key, None)
        return imported

    @api.get("/v1/catalog/reviews")
    async def catalog_reviews(user: Student, course: Annotated[str, Query(max_length=30)],
                              instructor: Annotated[str, Query(min_length=2, max_length=120)],
                              term: CatalogTerm = snapshot.term):
        code = course_code(course)
        if not code or code.replace(" ", "") != course.upper().replace(" ", ""):
            raise HTTPException(422, "Supply an exact course code such as COMS W1004.")
        name = normalized_name(instructor)
        # Use the published spelling from an actual offering. Never send a name
        # supplied by the caller to an online people search.
        async with httpx.AsyncClient(timeout=8) as client:
            rows, _, _ = await directory_rows(client, term, stored=stored_rows)
            def find_instructor():
                for row in rows:
                    fields = section_payload(row)
                    if fields[1] == code:
                        for listed in fields[19]:
                            if normalized_name(listed) == name:
                                return listed
                return None

            try:
                listed = await run_in_threadpool(find_instructor)
            except ValueError:
                raise HTTPException(502, "The Directory returned malformed section data.") from None
            if not listed:
                raise HTTPException(404, "No matching published course and instructor for this term.")
            section = SimpleNamespace(id=code, course_id=code, instructor=listed)
            reviews, warnings = await fetch_reviews(client, [section], per_pair_limit=20)
        return {"course_code": code, "reviews": reviews, "warnings": warnings}

    @api.get("/v1/profile", response_model_exclude_none=True)
    async def read_profile(user: Student) -> ProfileSettings | None:
        def load():
            profile = store.get("profiles", user, "planning")
            return profile if profile is not None or not (cloud_students and catalog) else catalog.load_preferences(user)

        return await run_in_threadpool(cloud_operation, load)

    async def current_profile_inputs(user, previous=None):
        saved = await read_profile(user)
        latest = saved.to_plan_input() if saved else None
        if latest is None or previous is None:
            return latest or previous
        if previous.profile.major != latest.profile.major:
            return latest
        fields = {"major", "minor", "year", "graduation_term", "min_credits", "max_credits", "interests", "completed_courses",
                  "preferred_workload", "preferred_courses", "preferred_instructors", "earliest_start", "latest_end"}
        updates = latest.profile.model_dump(include=fields)
        return previous.model_copy(update={"profile": previous.profile.model_copy(update=updates)})

    @api.put("/v1/profile", response_model_exclude_none=True)
    async def save_profile(body: ProfileSettings, user: Student) -> ProfileSettings:
        def save():
            with store.transaction():
                if cloud_students and isinstance(store, PostgresStore):
                    catalog.save_preferences(user, body, connection=store.connection.get())
                store.put("profiles", user, "planning", body)

        await run_in_threadpool(cloud_operation, save)
        return body

    async def transcript_body(request, limit, too_large):
        document = bytearray()
        try:
            async with asyncio.timeout(15):
                async for chunk in request.stream():
                    if len(document) + len(chunk) > limit:
                        raise HTTPException(413, too_large)
                    document.extend(chunk)
        except TimeoutError:
            raise HTTPException(408, "The upload took too long. Try a smaller image or PDF.") from None
        if not document:
            raise HTTPException(422, "The transcript file is empty.")
        return bytes(document)

    @api.post("/v1/transcripts/extract", response_model_exclude_unset=True)
    async def extract_transcript(request: Request, user: Student) -> TranscriptImport:
        document = await transcript_body(request, transcript_limit, f"Upload one transcript up to {4 if hosted else 12} MB.")
        try:
            return await run_in_threadpool(import_transcript, document, allow_ocr=not hosted)
        except TranscriptTimeout as exc:
            raise HTTPException(504, str(exc)) from None
        except TranscriptError as exc:
            raise HTTPException(422, str(exc)) from None

    @api.post("/v1/transcripts/extract-image-text", response_model_exclude_unset=True)
    async def extract_image_text(request: Request, user: Student) -> TranscriptImport:
        data = await transcript_body(request, 128_000, "The recognized text is too long. Try a cropped screenshot.")
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            raise HTTPException(422, "Could not read the recognized text. Try uploading the image again.") from None
        return TranscriptImport(method="image_ocr", courses=parse_course_rows(text))

    @api.get("/health")
    async def health():
        return {"status": "ok", "demo_snapshot": snapshot.demo and not use_live, "live_catalog": use_live,
                "planning_terms": list(TERM_DATES) if use_live else [snapshot.term],
                "calendar_write": not guest_mode and calendar_write.configured() and identity not in api.dependency_overrides,
                "google_services": {
                    key: not guest_mode and service.configured()
                    for key, service in (("calendar", calendar), ("calendar/write", calendar_write), ("gmail", gmail))
                }}

    @api.get("/v1/session/config")
    async def session_config(request: Request, response: Response):
        config = {"sign_in_required": cloud_students, "transcript_limit": transcript_limit, "transcript_ocr": not hosted}
        if guest_mode:
            if not GUEST_TOKEN.fullmatch(request.cookies.get(GUEST_COOKIE, "")):
                response.set_cookie(GUEST_COOKIE, token_urlsafe(32), path="/", secure=True, httponly=True,
                                    samesite="lax", max_age=30 * 24 * 60 * 60)
            return {**config, "guest_mode": True}
        if not cloud_students:
            return config
        project, key = api.state.supabase_url, api.state.supabase_key
        public = bool(key and key.startswith("sb_publishable_"))
        if key and not public:
            # Older Supabase projects may still use a JWT-formatted anon key.
            try:
                payload = key.split(".")[1]
                claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
                public = isinstance(claims, dict) and claims.get("role") == "anon"
            except (IndexError, ValueError):
                pass
        if not project.startswith("https://") or not key or not public or not catalog:
            raise HTTPException(503, "Configure the hosted planner's Supabase connection and public auth settings.")
        return {**config, "supabase_url": project, "supabase_key": key}

    @api.post("/v1/plans")
    async def create_plan(body: PlanInput, user: Student) -> ScheduleResult | Blocked:
        result, source = await build_plan(user, body)
        return persist_plan(user, body, result, source)

    async def draft_inputs(user):
        saved = await read_profile(user)
        return saved.to_plan_input() if saved else None

    def schedule_draft(user, term):
        return store.get("schedule_drafts", user, term) or ScheduleDraft(term=term)

    def check_draft_revision(draft, revision):
        if (draft.term, draft.revision) != (revision.term, revision.expected_revision):
            raise HTTPException(409, "Your draft changed. Reload it before making another change.")

    async def draft_catalog(user, inputs):
        effective, unavailable = await optional_calendar_availability(user, inputs)
        try:
            source = await live_planner.load_snapshot(effective) if live_planner else snapshot
        except SourceUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        if (source.term, source.major) != (inputs.term, inputs.profile.major):
            raise HTTPException(409, "No verified catalog is available for this school, major, and term.")
        return effective, source, unavailable

    def check_draft_fit(draft, inputs, source):
        codes = workflow.validator.current_section_errors(draft.candidate(), inputs, source)
        if codes:
            labels = {"SECTION_NOT_OFFERED": "a section is no longer open", "SECTION_CHANGED": "a section’s published details changed",
                      "PREREQ_UNMET": "a prerequisite is missing", "PREREQ_UNKNOWN": "a prerequisite could not be verified",
                      "SECTION_TIME_CONFLICT": "two class meetings overlap", "CALENDAR_CONFLICT": "a meeting overlaps your availability",
                      "CREDITS_OUT_OF_RANGE": f"review requires {inputs.profile.min_credits:g}–{inputs.profile.max_credits:g} credits",
                      "DUPLICATE_COURSE": "the course is already in your draft", "ALREADY_COMPLETED": "a course appears in your completed history",
                      "HARD_CONSTRAINT_VIOLATION": "a meeting conflicts with your time preferences"}
            raise HTTPException(409, "The draft needs attention: " + "; ".join(
                labels.get(code, code.replace("_", " ").lower()) for code in codes) + ".")

    @api.get("/v1/schedule-draft")
    async def get_schedule_draft(response: Response, user: Student) -> ScheduleDraft | None:
        response.headers["Cache-Control"] = "private, no-store"
        inputs = await draft_inputs(user)
        return schedule_draft(user, inputs.term) if inputs else None

    @api.get("/v1/schedule-draft/options")
    async def schedule_draft_options(response: Response, user: Student,
                                     q: Annotated[str, Query(max_length=100)] = "") -> DraftOptions:
        response.headers["Cache-Control"] = "private, no-store"
        inputs = await draft_inputs(user)
        if not inputs:
            raise HTTPException(409, "Save a planning profile with a supported school and major first.")
        draft = schedule_draft(user, inputs.term)
        effective, source, unavailable = await draft_catalog(user, inputs)
        candidate = draft.candidate()
        choices = fitting_sections(workflow, effective, source, candidate, query=q.strip(), limit=8)
        cards = []
        for sections in choices:
            card = suggestion_card(sections, source.reviews)
            card.fit_reason = addition_reason(sections[0], inputs, source, candidate)
            cards.append(card)
        return DraftOptions(term=draft.term, revision=draft.revision, options=cards, calendar_unavailable=unavailable)

    @api.put("/v1/schedule-draft")
    async def edit_schedule_draft(body: DraftChange, user: Student) -> ScheduleDraft:
        inputs = await draft_inputs(user)
        if not inputs or inputs.term != body.term:
            raise HTTPException(409, "Your planning term changed. Reload the draft for the new term.")
        prior = schedule_draft(user, inputs.term)
        check_draft_revision(prior, body)
        if body.action == "remove":
            course = next((s.course_id for s in prior.sections if s.id == body.section_id), None)
            if not course:
                raise HTTPException(404, "That section is not in your draft.")
            sections = [s for s in prior.sections if s.course_id != course]
        else:
            effective, source, _ = await draft_catalog(user, inputs)
            by_id = {s.id: s for s in source.sections}
            lead = by_id.get(body.section_id)
            if not lead or not lead.credits:
                raise HTTPException(404, "That course section is not in the verified catalog.")
            proposed = linked_bundle(lead, by_id)
            if len([s for s in proposed if s.credits]) != 1 or any(s.course_id != lead.course_id for s in proposed):
                raise HTTPException(409, "The required linked sections could not be verified as one course.")
            sections = [*prior.sections, *proposed]
            partial = effective.model_copy(update={"profile": effective.profile.model_copy(update={"min_credits": 0, "course_count": None})})
            check_draft_fit(prior.model_copy(update={"sections": sections}), partial, source)
            if len(eligible_sections(proposed, partial)) != len(proposed):
                raise HTTPException(409, "This section or its linked meetings do not meet your planning profile’s eligibility rules.")
        with store.transaction():
            check_draft_revision(schedule_draft(user, body.term), body)
            updated = ScheduleDraft(term=body.term, revision=body.expected_revision + 1, sections=sections)
            store.put("schedule_drafts", user, body.term, updated)
        return updated

    @api.post("/v1/schedule-draft/review")
    async def review_schedule_draft(body: DraftRevision, user: Student) -> ScheduleResult:
        inputs = await draft_inputs(user)
        if not inputs or inputs.term != body.term:
            raise HTTPException(409, "Your planning term changed. Reload the draft for the new term.")
        draft = schedule_draft(user, inputs.term)
        check_draft_revision(draft, body)
        effective, source, unavailable = await draft_catalog(user, inputs)
        check_draft_fit(draft, effective, source)
        by_id = {section.id: section for section in source.sections}
        candidate = draft.candidate().model_copy(update={"sections": [by_id[s.id] for s in draft.sections]})
        result = workflow.finish(effective, source, ([candidate], [candidate], False, []))
        result.revision_note = "Review your hand-picked classes before selecting this schedule."
        with store.transaction():
            check_draft_revision(schedule_draft(user, body.term), body)
            return persist_plan(user, inputs, update_calendar_note(result, unavailable), source)

    @api.get("/v1/plans/selected")
    async def selected_plan(response: Response, user: Student) -> PlanView | None:
        response.headers["Cache-Control"] = "private, no-store"
        record = await run_in_threadpool(cloud_operation, selected_plan_for, user)
        if record is not None:
            return record.view()
        if cloud_students and catalog:
            saved = await run_in_threadpool(cloud_operation, catalog.latest_selected_schedule, user)
            if saved is not None:
                return PlanView(plan=saved, revision=0, selected_candidate_id=saved.recommended.candidate.id)
        return None

    @api.get("/v1/plans/{plan_id}")
    async def get_plan(plan_id: UUID, user: Student) -> PlanView:
        return plan_for(user, plan_id).view()

    @api.get("/v1/comparison/reference")
    def comparison_reference():
        report = Path(__file__).resolve().parents[1] / "docs" / "columbia-evaluation-degree-fit.md"
        try:
            benchmark = report.read_text(encoding="utf-8")
        except FileNotFoundError:
            benchmark = None
        try:
            data = json.loads(report.with_suffix(".json").read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            data = {}
        cases, metadata = (data, {}) if isinstance(data, list) else (data.get("cases", []), data.get("metadata", {}))
        return {"prompt": ONE_SHOT_PROMPT, "benchmark": benchmark, "cases": cases, "benchmark_metadata": metadata}

    @api.get("/v1/comparison/history")
    def comparison_history(user: Student, response: Response):
        response.headers["Cache-Control"] = "private, no-store"
        return store.for_owner("comparisons", user, limit=25)

    @api.get("/v1/chat/searches")
    def saved_searches(user: Student, response: Response):
        response.headers["Cache-Control"] = "private, no-store"
        return [{"id": saved.message_id, "query": body.message, "result_type": saved.result.type}
                for body, saved in store.for_owner("messages", user, limit=25)
                if blocked_request(body.message) is None]

    def visible_chats(user):
        return [(chat_id, " ".join(message.split())[:100]) for chat_id, message in store.recent_chats(user)
                if blocked_request(message) is None][:3]

    @api.get("/v1/chat/history")
    def chat_history(response: Response, user: Student):
        response.headers["Cache-Control"] = "private, no-store"
        return [{"conversation_id": chat_id, "title": message} for chat_id, message in visible_chats(user)]

    @api.get("/v1/chat/notebook")
    def notebook(response: Response, user: Student, conversation_id: UUID | None = None):
        response.headers["Cache-Control"] = "private, no-store"
        if conversation_id is None:
            recent = visible_chats(user)
            if not recent:
                return {"conversation_id": None, "turns": []}
            conversation_id = UUID(recent[0][0])
        elif store.get("conversations", user, conversation_id) is None:
            raise HTTPException(404, "Conversation not found.")
        turns = [{"message": body.message, "reply": reply}
                 for body, reply in store.chat_turns(user, conversation_id) if blocked_request(body.message) is None]
        return {"conversation_id": conversation_id if turns else None, "turns": turns}

    def baseline_key(record):
        return f"{record.result.plan_id}:{record.result.recommended.candidate.id}:{baseline_model}:{ONE_SHOT_VERSION}"

    @api.post("/v1/plans/{plan_id}/one-shot")
    async def one_shot(plan_id: UUID, user: Student):
        record = plan_for(user, plan_id)
        key = baseline_key(record)
        existing = store.get("one_shots", user, key)
        if existing is not None and not existing.validation_errors:
            with span("tool", "Read saved One Shot proposal"):
                return existing
        if not comparison_model:
            raise HTTPException(503, "Configure OpenAI to run One Shot.")
        try:
            proposal = await generate_one_shot(baseline_model, record.inputs, record.snapshot, workflow)
        except Exception as exc:
            logger.warning("One Shot unavailable (%s)", type(exc).__name__)
            if isinstance(exc, (TimeoutError, APITimeoutError)):
                detail = "One Shot timed out after a retry. Please try again."
            elif isinstance(exc, RateLimitError):
                detail = "The One Shot model is rate limited. Please try again shortly."
            elif isinstance(exc, (APIConnectionError, InternalServerError)):
                detail = "The One Shot model could not be reached. Please try again."
            else:
                detail = "One Shot is temporarily unavailable. Check the run trace."
            raise HTTPException(503, detail) from exc
        with store.transaction():
            existing = store.get("one_shots", user, key)
            if existing is None or existing.validation_errors:
                store.put("one_shots", user, key, proposal)
                existing = proposal
        return existing

    @api.post("/v1/plans/{plan_id}/evaluate")
    async def evaluate(plan_id: UUID, user: Student):
        record = plan_for(user, plan_id)
        proposal = store.get("one_shots", user, baseline_key(record))
        if proposal is None:
            raise HTTPException(409, "Run One Shot before evaluating.")
        if not comparison_model:
            raise HTTPException(503, "Configure OpenAI to run the judge.")
        primary = record.result.recommended.candidate
        sections = {s.id: s for s in [*primary.sections, *proposal.candidate.sections]}
        reviews = {(r.section_id, r.source.id): r for r in record.snapshot.reviews if r.section_id in sections}
        warnings = []
        with span("skill", "Collect shared comparison evidence") as evidence:
            if not record.snapshot.demo:
                uncovered = set(sections) - {r.section_id for r in reviews.values()}
                if uncovered:
                    try:
                        async with asyncio.timeout(12), httpx.AsyncClient(timeout=7) as client:
                            extra, warnings = await fetch_reviews(client, [sections[id_] for id_ in sorted(uncovered)])
                        reviews.update({(r.section_id, r.source.id): r for r in extra})
                    except (httpx.HTTPError, TimeoutError):
                        warnings = ["Some CULPA review evidence was unavailable."]
            community = community_evidence(sections.values())
            evidence.update(review_count=len(reviews), community_sources=len(community))
        try:
            result = await judge_schedules(comparison_model, primary, proposal, record.inputs, record.snapshot,
                                           workflow, list(reviews.values()), community)
        except Exception as exc:
            logger.warning("Schedule judge unavailable (%s)", type(exc).__name__)
            raise HTTPException(503, "Comparison is temporarily unavailable. Check the run trace.") from exc
        result.evidence["warnings"] = warnings
        trace = active_trace.get()
        evaluation_id = trace.run_id if trace else str(uuid4())
        store.put("comparisons", user, evaluation_id, {
            "id": evaluation_id, "date": datetime.now(timezone.utc).isoformat(), "term": record.inputs.term,
            "preference": "", "judgment": result.model_dump(mode="json"),
            "planner": [{"course": s.course_id, "title": s.title} for s in primary.sections if s.credits],
            "one_shot": [{"course": s.course_id, "title": s.title} for s in proposal.candidate.sections if s.credits],
        })
        return result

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

    async def finish_calendar_cleanup(user, plan_id):
        record = plan_for(user, plan_id)
        if (not record.calendar_pending or store.get("active_plan", user, "current") != plan_id
            or guest_mode or not store.get("calendar_connections", user, "calendar_write")):
            return record.view()
        results = await remove_schedule_events(calendar_write, user, record.calendar_pending)
        if not results:
            return record.view()
        with store.transaction():
            current = plan_for(user, plan_id)
            completed = [results[event["id"]] for event in current.calendar_pending if event["id"] in results]
            current.calendar_pending = [event for event in current.calendar_pending if event["id"] not in results]
            counts = current.calendar_cleanup or {}
            current.calendar_cleanup = {status: counts.get(status, 0) + completed.count(status)
                                        for status in ("removed", "absent", "skipped")}
            current.calendar_cleanup["pending"] = len(current.calendar_pending)
            store.put("plans", user, plan_id, current)
            return current.view()

    @api.post("/v1/plans/{plan_id}/calendar-cleanup")
    async def retry_calendar_cleanup(plan_id: UUID, user: Student) -> PlanView:
        if store.get("active_plan", user, "current") != plan_id:
            raise HTTPException(404, "Current schedule not found.")
        return await finish_calendar_cleanup(user, plan_id)

    @api.post("/v1/plans/{plan_id}/selection")
    async def select(plan_id: UUID, body: Selection, user: Student) -> PlanView:
        initial = plan_for(user, plan_id)
        saved = initial.approvals.get(body.idempotency_key)
        if saved:
            if saved[0] != body:
                raise HTTPException(409, "Idempotency key reused with different inputs.")
            if initial.revision == saved[1].revision and store.get("active_plan", user, "current") == plan_id:
                return await finish_calendar_cleanup(user, plan_id)
            return saved[1]
        original_conditions = initial.pending[1] if initial.pending else initial.inputs
        pure_drop = bool(initial.drop_courses and initial.selected is None)
        # FreeBusy includes exported meetings and would flag unchanged slots during a pure drop.
        review_inputs, unavailable = ((original_conditions, False) if pure_drop else
                                      await optional_calendar_availability(user, original_conditions))
        current_catalog = None
        if live_planner and not pure_drop:
            try:
                current_catalog = await live_planner.load_snapshot(review_inputs)
            except SourceUnavailable as exc:
                raise HTTPException(503, "The term catalog is unavailable. Try again before selecting this schedule.") from exc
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
            choices = [result.recommended, *result.alternatives]
            selected = next((item for item in choices if item.candidate.id == body.candidate_id), None)
            if selected is None:
                raise HTTPException(404, "Candidate not found in this plan revision.")
            removed_sections = []
            fixed = record.locked_section_ids if record.locked_from and record.selected is None else []
            if fixed:
                active = selected_plan_for(user)
                if not active or (active.selected.plan_id, active.revision) != record.locked_from:
                    raise HTTPException(409, "Your current schedule changed. Ask for the revision again.")
                previous = {section.id: section.meetings for section in active.selected.recommended.candidate.sections}
                proposed = {section.id: section.meetings for section in selected.candidate.sections}
                if any(section not in proposed or previous.get(section) != proposed[section] for section in fixed):
                    raise HTTPException(409, "A section you asked to keep changed. Review a new proposal.")
            if pure_drop:
                active = selected_plan_for(user)
                if (active is None or active.inputs.term != inputs.term
                    or (active.selected.plan_id, active.revision) != record.drop_from):
                    raise HTTPException(409, "Your current schedule changed. Ask for the drop again and review the new proposal.")
                previous = active.selected.recommended.candidate.sections
                removed_sections = [section for section in previous if section.course_id in record.drop_courses]
                kept = {section.id: section.meetings for section in previous if section.course_id not in record.drop_courses}
                if not removed_sections or kept != {section.id: section.meetings for section in selected.candidate.sections}:
                    raise HTTPException(409, "Your current schedule changed. Ask for the drop again and review the new proposal.")
            with span("validator", "Revalidate schedule before approval") as details:
                codes = workflow.validator.errors(selected.candidate, original_conditions, source)
                if not codes and not pure_drop:
                    codes = workflow.validator.errors(selected.candidate, review_inputs, source, calendar_exempt=fixed)
                if current_catalog is not None and not codes:
                    codes = workflow.validator.current_section_errors(
                        selected.candidate, review_inputs, current_catalog, calendar_exempt=fixed,
                    )
                details["codes"] = codes
            if codes:
                raise HTTPException(409, "This schedule no longer passes validation. Ask for an updated schedule and review the new sections.")
            if selected is not result.recommended:
                result = result.model_copy(update={
                    "recommended": selected.model_copy(update={"ranking_reason": None}),
                    "alternatives": [item.model_copy(update={"ranking_reason": None})
                                     for item in choices if item.candidate.id != body.candidate_id],
                    "revision_note": None,
                })
            if not pure_drop:
                result = update_calendar_note(result, unavailable)
            if cloud_students and isinstance(store, PostgresStore) and not result.demo:
                cloud_operation(catalog.save_schedule, user, inputs, result, selected=True,
                                connection=store.connection.get())
            record.result, record.selected, record.inputs, record.snapshot = result, result, inputs, source
            record.pending = None
            record.revision += 1
            if (pure_drop and not guest_mode and not result.demo
                    and store.get("calendar_connections", user, "calendar_write")):
                record.calendar_pending = section_events(user, removed_sections)
                if record.calendar_pending:
                    record.calendar_cleanup = {"pending": len(record.calendar_pending)}
            response = record.view()
            record.approvals[body.idempotency_key] = (body, response)
            store.put("plans", user, plan_id, record)
            store.put("active_plan", user, "current", plan_id)
        return await finish_calendar_cleanup(user, plan_id) if record.calendar_pending else response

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

    async def revise_plan(user, inputs, recent, current, prior_ids, focus, *, pure_drop=False):
        effective, unavailable = ((inputs, False) if pure_drop else
                                  await optional_calendar_availability(user, inputs))
        source = recent.snapshot
        if live_planner and not source.demo and not pure_drop:
            try:
                source = await live_planner.load_snapshot(effective)
            except SourceUnavailable as exc:
                return Blocked(codes=["LIVE_CATALOG_UNAVAILABLE"], message=str(exc)), None
        earlier = []
        reviews = {(review.section_id, review.source.id): review for review in recent.snapshot.reviews}
        for plan_id in prior_ids:
            record = store.get("plans", user, plan_id)
            if record and record.snapshot.id == source.id:
                earlier.append(record.result)
                for review in record.snapshot.reviews:
                    reviews.setdefault((review.section_id, review.source.id), review)
        source = source.model_copy(update={"reviews": list(reviews.values())})
        result = workflow.revisit(effective, source, current, focus=focus, earlier=earlier)
        if result is not None:
            return update_calendar_note(result, unavailable), source
        with span("skill", "Regenerate after existing candidates miss the preference"):
            previous = current.recommended.candidate.sections
            if live_planner and not pure_drop:
                result, source = await live_planner.plan(effective, previous=previous, focus=focus)
            else:
                result = workflow.run(effective, source, previous=previous, focus=focus)
        if isinstance(result, ScheduleResult):
            recommended = result.recommended
            missing = focus.missing(recommended.candidate, recommended.instructor_context)
            if "a different schedule" in missing or (focus.locked_sections is not None and any(
                item.startswith("course ") for item in missing
            )):
                return Blocked(codes=["NO_MATCHING_ALTERNATIVE"],
                               message="The search did not find another valid schedule under the current constraints."), source
            if missing:
                result.revision_note = (
                    "The planner searched again and found a valid schedule, but could not verify "
                    + ", ".join(missing) + "."
                )
            else:
                result.revision_note = "Existing candidates did not match the request. The planner built and verified new schedules."
        elif result.type == "blocked" and any(code not in {"LIVE_CATALOG_UNAVAILABLE", "SNAPSHOT_UNAVAILABLE"}
                                             for code in result.codes) and not (
            {"BELOW_RECOMMENDED_COURSE_COUNT", "RECOMMENDED_LOAD_UNAVAILABLE"} & set(result.codes)
        ):
            result.message = ("No verified change fits while keeping your other sections fixed. The saved schedule is still active."
                              if focus.locked_sections is not None else
                f"No verified schedule met the updated constraints within the "
                f"{inputs.profile.max_credits:g}-credit cap. Review the search trace for the limiting checks."
            )
        return update_calendar_note(result, unavailable), source

    async def suggest_courses(user, query, topic, *, replacement=False):
        record = selected_plan_for(user)
        selected = record.view() if record else await selected_plan(Response(), user)
        inputs = await current_profile_inputs(user, record.inputs if record else None)
        if inputs is None:
            return Message(message="Save your planning profile so I can check which Columbia courses match your completed courses and availability.")
        term = requested_term(query) or inputs.term
        explicitly_adding = bool(re.search(r"\b(?:add|fit around|overlap|conflict|current schedule|saved schedule)\b", query, re.I))
        if explicitly_adding and selected and term != inputs.term:
            return Message(message="That term differs from your saved schedule. Select a schedule for that term first.")

        using_saved = bool(selected and term == inputs.term)
        empty = ScheduleDraft(term=term).candidate()
        schedule = selected.plan.recommended.candidate if using_saved else schedule_draft(user, term).candidate()
        if replacement and not using_saved:
            return Message(message="Select your current schedule for this term so I can check replacements.")
        original = schedule
        outgoing = None
        if replacement:
            named = mentioned_courses(query, original.sections)
            if not named and record is not None:
                named = mentioned_courses(query, previously_dropped_sections(user, record))
            if len(named) != 1:
                return Message(message="Which class should I use for the replacement? Give me its name or course code.")
            outgoing = next(iter(named))
            kept = [s for s in original.sections if s.course_id != outgoing]
            schedule = original.model_copy(update={"sections": kept, "credits": sum(s.credits for s in kept)})
        if any(not section.meetings for section in schedule.sections) and (explicitly_adding or replacement):
            return Message(message="Some saved classes have unpublished meeting times. I can check additions once their times are available.")

        inputs = inputs.model_copy(update={"term": term})
        if not using_saved and selected:
            # An earlier term's fixed commitments do not constrain this term.
            inputs = inputs.model_copy(update={"busy_blocks": []})
        inputs, calendar_unavailable = await optional_calendar_availability(user, inputs)
        try:
            async with asyncio.timeout(10):
                source = await live_planner.load_snapshot(inputs) if live_planner else record.snapshot if record else snapshot
        except SourceUnavailable as exc:
            return Message(message=str(exc))
        except (TimeoutError, httpx.HTTPError):
            return Message(message="I couldn’t verify current section availability. Try again shortly.")
        if (source.term, source.major) != (inputs.term, inputs.profile.major):
            return Message(message="I couldn’t find a verified Columbia catalog for your program and requested term.")
        if using_saved and record is None and not {s.id for s in schedule.sections} <= {s.id for s in source.sections}:
            return Message(message="I couldn’t match your saved classes to the term catalog. Open Current Schedule and check the term.")

        humanities = bool(re.search(r"\b(?:humanities|liberal arts)\b", query, re.I))
        cs_only = bool(CS_REPLACEMENT.search(query) or CS_COURSE_QUESTION.search(query) or topic.casefold() in {"cs", "computer science"} or (
            outgoing and not topic and not humanities and computer_science_subject(outgoing.split()[0])
        ))
        match = {"cs_only": cs_only, "humanities": humanities,
                 "query": "" if cs_only or humanities else topic, "one_section_per_course": True, "replacing": outgoing}

        with span("skill", "Find eligible sections in the term catalog") as details:
            options = fitting_sections(workflow, inputs, source, schedule, **match)
            needs_change = bool(not options and topic and schedule.sections and not (explicitly_adding or replacement or cs_only))
            if needs_change:
                scheduled = {section.course_id for section in schedule.sections}
                available = source.model_copy(update={"sections": [
                    section for section in source.sections if section.course_id not in scheduled
                ]})
                schedule = empty
                options = fitting_sections(workflow, inputs, available, schedule, **match)
            details.update(fixed_sections=len(schedule.sections), calendar_blocks=len(inputs.busy_blocks),
                           matching_section_ids=[sections[0].id for sections in options])
        calendar_checked = bool(inputs.google_calendar_ids and not calendar_unavailable)
        coverage = (" Google Calendar availability could not be verified." if calendar_unavailable else
                    "" if calendar_checked else " Google Calendar was not checked.")
        replacing_in_plan = outgoing if schedule.sections != original.sections else None
        context = (f"Taking {outgoing} out would leave {schedule.credits:g} credits."
                   if replacing_in_plan else
                   f"{outgoing} is already out of this plan, which has {schedule.credits:g} credits."
                   if outgoing else f"Your saved plan has {schedule.credits:g} credits.")
        completed = set(inputs.profile.completed_courses)
        before = requirement_assignment(source.requirements, completed,
                                        [s.course_id for s in original.sections if s.credits])
        kept = [s.course_id for s in schedule.sections if s.credits]
        without = requirement_assignment(source.requirements, completed, kept)
        affected = {index for index, _ in before.keys() - without.keys()}
        citations = {source.requirements[index].source.id: source.requirements[index].source for index in sorted(affected)}
        if not options:
            if needs_change:
                return Message(message="I found no open sections matching that subject that I could verify against your course history and availability.")
            category = "CS " if cs_only else "humanities " if humanities else ""
            cap = suggestion_credit_cap(inputs.profile)
            spare = max(0, cap - schedule.credits)
            lines = [f"{context} There {'is' if spare == 1 else 'are'} {spare:g} "
                     f"credit{'' if spare == 1 else 's'} available under your {cap:g}-credit cap. "
                     f"I couldn't verify an open {category}section that fits."]
            if citations:
                lines.append("Deferring it would leave a slot in " + ", ".join(
                    item.title for item in citations.values()
                ) + " outstanding.")
            if cs_only:
                watchlist = cs_watchlist(workflow, inputs, source, schedule, replacing=outgoing)
                if watchlist:
                    lines.append("These are worth checking in Vergil:")
                    for section, reason in watchlist:
                        lines.append(f"• {section.course_id} · {section.title} ({section.credits:g} credits) — {reason}.")
                        citations[section.source.id] = section.source
                if not outgoing:
                    lines.append("If you’re open to a swap, name a course you could defer and I’ll check CS options against the rest of your schedule.")
            return Message(message="\n".join(lines) + coverage, citations=list(citations.values()))

        leads = [sections[0] for sections in options]
        # Teacher enrichment checks the course and instructor identity in stored reviews.
        cards = [suggestion_card(sections, source.reviews) for sections in options]
        missing = [lead for lead, card in zip(leads, cards) if lead.instructor and card.review_summary is None]
        if missing and not source.demo:
            try:
                with span("agent", "Teacher Agent · course suggestion reviews") as details:
                    async with asyncio.timeout(8), httpx.AsyncClient(timeout=5, follow_redirects=True) as client:
                        reviews, _ = await fetch_reviews(client, missing)
                    details["matched_reviews"] = len(reviews)
                    cards = [suggestion_card(sections, [*source.reviews, *reviews]) for sections in options]
            except (TimeoutError, httpx.HTTPError):
                pass
        if needs_change:
            for card in cards:
                card.fit_reason = addition_reason(card.sections[0], inputs, source, empty)
            return Message(message=("These Columbia sections match your course history and availability. "
                                    "They would require a change to your current timetable or credit load." + coverage),
                           course_suggestions=cards, can_propose_addition=False)

        checks = "your current classes and connected calendar" if calendar_checked else (
            "your current classes and saved availability" if inputs.busy_blocks else "your current classes"
        )
        for card in cards:
            section = card.sections[0]
            total = schedule.credits + sum(s.credits for s in card.sections)
            after = requirement_assignment(source.requirements, completed, [*kept, section.course_id])
            lost = {index for index, _ in before.keys() - after.keys()} & affected
            degree_note = " Still outstanding: " + ", ".join(
                source.requirements[index].source.title for index in sorted(lost)
            ) + "." if lost else ""
            card.fit_reason = (f"{total:g} credits with this option. "
                               + addition_reason(section, inputs, source, schedule) + degree_note)
        label = "CS " if cs_only else "humanities " if humanities else ""
        if replacing_in_plan:
            checks = checks.replace("your current classes", "the other classes in your plan")
        first = cards[0].sections[0]
        if not using_saved:
            message = ("These open Columbia sections fit your current draft." if schedule.sections else
                       "These open Columbia sections fit your saved course history and time preferences.")
            return Message(message=message + coverage, course_suggestions=cards, can_propose_addition=False)
        return Message(message=f"{context} I'd start with {first.course_id} · {first.title}. "
                               f"These published {label}sections fit around {checks}.{coverage}",
                       course_suggestions=cards, citations=list(citations.values()),
                       replacement_course=replacing_in_plan)

    async def professor_reviews(message, plan, conversation, *, catalog=None, include_reviews=True):
        recommendation = plan.recommended if plan else None
        sections = [section for section in recommendation.candidate.sections if section.credits] if recommendation else []
        named = mentioned_courses(message, sections)
        course_opinion = COURSE_INSTRUCTOR_OPINION.search(message)
        if not named and not course_opinion and (INSTRUCTOR_OPINION.search(message)
                                                or re.search(r"\b(?:this|that) (?:class|course)\b", message, re.I)):
            named = {s.course_id for s in sections if s.course_id == conversation.review_course}
        using_catalog = False
        if not named and catalog:
            named = mentioned_courses(message, catalog.sections)
            if named:
                listed = {}
                for section in sorted(catalog.sections, key=lambda s: (s.status != "open", not s.instructor)):
                    if section.credits and section.course_id in named:
                        listed.setdefault((section.course_id, section.instructor), section)
                sections = list(listed.values())[:6]
                using_catalog = True
        conversation.awaiting_review_course = False
        if named:
            sections = [section for section in sections if section.course_id in named]
        elif course_opinion:
            return Message(message=f"I couldn’t match “{course_opinion['course']}” to a published section. What’s the course code and term?")
        elif not sections:
            return Message(message="Which course should I look up? Give me a title or course code, or select your schedule so I can use your section.")
        elif course_codes(message):
            conversation.awaiting_review_course = True
            return Message(message="That course is outside the schedule I’m reviewing. Choose " +
                                   ", ".join(s.course_id for s in sections) + ".")
        elif not re.search(r"\b(?:all|each|every|my professors)\b", message, re.I) and len(sections) != 1:
            conversation.awaiting_review_course = True
            return Message(message="Which course should I look up? " + ", ".join(s.course_id for s in sections) + ".")
        if len(sections) == 1 and not using_catalog:
            conversation.review_course = sections[0].course_id
        cached = {}
        for review in catalog.reviews if catalog else ():
            cached.setdefault(review.section_id, {})[review.source.id] = review
        for context in recommendation.instructor_context if recommendation else ():
            for review in context.reviews:
                cached.setdefault(review.section_id, {})[review.source.id] = review
        missing = [s for s in sections if include_reviews and s.instructor and not cached.get(s.id)]
        demo = catalog.demo if using_catalog else plan.demo
        if missing and not demo:
            try:
                with span("skill", "Find CULPA reviews for the scheduled course and instructor"):
                    async with asyncio.timeout(10), httpx.AsyncClient(timeout=6, follow_redirects=True) as client:
                        reviews, _ = await fetch_reviews(client, missing)
                for review in reviews:
                    cached.setdefault(review.section_id, {})[review.source.id] = review
            except (TimeoutError, httpx.HTTPError):
                pass
        lines, citations = [], {}
        requesting_recommendation = bool(re.search(r"\brecommend\w*\b", message, re.I))
        for section in sections:
            name = section.instructor or "Instructor pending"
            lines.append(f"{section.course_id} · {section.title} · {name}")
            citations[section.source.id] = section.source
            if not include_reviews:
                continue
            matched = list(cached.get(section.id, {}).values())[:3]
            review = suggestion_card([section], matched, recommend_instructor=requesting_recommendation)
            if review.review_summary:
                lines[-1] += "\n" + review.review_summary
                for item in matched:
                    citations[item.source.id] = item.source
            else:
                lines[-1] += "\nNo matched reviews are available for this course and instructor."
        return Message(message="\n\n".join(lines), citations=list(citations.values()))

    async def instructor_course_answer(lookup, source, term):
        name, course_query, teaching_only = lookup
        listed = {}

        def add(code, title, instructor, citation):
            if same_instructor(name, instructor):
                listed.setdefault(code, (" ".join(title.split()), instructor, citation))

        with span("agent", "Teacher Agent · course and instructor lookup") as details:
            for section in source.sections if source.term == term else ():
                if section.credits:
                    add(section.course_id, section.title, section.instructor, section.source)
            reviews, culpa_available = {}, False
            if use_live or not source.demo:
                async with httpx.AsyncClient(timeout=4) as client:
                    try:
                        async with asyncio.timeout(6):
                            rows, _, _ = await directory_rows(client, term, stored=stored_rows)
                            for row in rows:
                                if not any(same_instructor(row.get(f"Instructor{i}Name"), name) for i in range(1, 5)):
                                    continue
                                try:
                                    fields = section_payload(row)
                                except ValueError:
                                    continue
                                code, call = fields[1], fields[5]
                                if not course_code(code):
                                    continue
                                instructor = next(value for value in fields[19] if same_instructor(value, name))
                                title = fields[2]
                                if sections := bulletin_index().get(code):
                                    title = sections[3] if len(sections) > 3 else title
                                add(code, title, instructor, Citation(
                                    id=f"directory:{term}:{call}", kind="section", title=f"{code} section {fields[6][-3:]} · Columbia Directory",
                                    url=f"https://vergil.columbia.edu/vergil/class/{registrar_term(term)}/{call}"))

                            # The Directory feed can be unavailable. Try the published Bulletin page
                            # for an exact matching course, using only a URL from the pinned catalog.
                            if course_query and term in TERM_DATES and not any(
                                review_course_matches(course_query, code, title)
                                for code, (title, _, _) in listed.items()
                            ):
                                urls = list(dict.fromkeys(
                                    entry[0] for code, entry in bulletin_index().items()
                                    if review_course_matches(course_query, code, entry[3] if len(entry) > 3 else "")
                                ))[:3]

                                async def from_bulletin(url):
                                    response = await public_evidence_get(client, url)
                                    response.raise_for_status()
                                    return list(bulletin_sections(response.text, url, term))

                                pages = await asyncio.gather(*(from_bulletin(url) for url in urls), return_exceptions=True)
                                for page in pages:
                                    if isinstance(page, list):
                                        for section in page:
                                            add(section.course_id, section.title, section.instructor, section.source)
                    except (TimeoutError, httpx.HTTPError, ValueError, psycopg2.Error):
                        pass
                    # Only look up a name that the app can verify is a published Columbia instructor.
                    known_instructor = next((item[1] for item in listed.values()), None) or next(
                        (s.instructor for s in source.sections if same_instructor(s.instructor, name)), None
                    )
                    if known_instructor:
                        try:
                            async with asyncio.timeout(6):
                                matched_codes = [code for code, (title, _, _) in listed.items()
                                                 if course_query and review_course_matches(course_query, code, title)]
                                reviews = await fetch_instructor_history(
                                    client, known_instructor, matched_codes[0] if len(matched_codes) == 1 else course_query
                                )
                                culpa_available = True
                        except (TimeoutError, httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
                            pass
            verified_name = next((item[1] for item in listed.values()), None)
            if not verified_name and not reviews:
                return Message(message=f"I couldn’t verify a published Columbia listing for {name}. "
                                       "Try a course code or a term when they taught the class.")
            display = " ".join(word.title() for word in normalized_name(verified_name or name).split())
            year, season = term.split("-", 1)
            label = f"{season.title()} {year}"
            current = {code: item for code, item in listed.items()
                       if not course_query or review_course_matches(course_query, code, item[0])}
            citations = {entry[2].id: entry[2] for entry in current.values()}
            lines = []
            if current:
                lines.append(f"{display} is listed for {label} in " +
                             ", ".join(f"{code} ({entry[0]})" for code, entry in sorted(current.items())) + ".")
            elif course_query:
                lines.append(f"I couldn’t verify that {display} is listed for {course_query} in {label}.")
            else:
                lines.append(f"I couldn’t verify a {label} course listing for {display}.")
            if teaching_only and reviews:
                lines.append("Recent CULPA reviews for this instructor also cover " +
                             ", ".join(f"{code} ({title})" for code, (title, _) in sorted(reviews.items())) + ".")
            elif reviews:
                lines.append("**CULPA reviews from past offerings**")
                for code, (title, items) in sorted(reviews.items()):
                    lines.append(f"**{code} · {title}**\n" + summarize_reviews(items[:4]))
            elif not teaching_only:
                lines.append("CULPA returned no verified reviews for this course and instructor." if culpa_available else
                             "I couldn’t verify CULPA reviews for that pair right now.")
            for _, items in reviews.values():
                citations.update((review.source.id, review.source) for review in items[:1])
            details["summary"] = f"Matched {len(current)} catalog courses and {len(reviews)} CULPA course pairs."
            return Message(message="\n\n".join(lines), citations=list(citations.values())[:12])

    async def named_professor_reviews(name, source, current):
        with span("agent", "Teacher Agent · named professor") as details:
            sections = [s for s in source.sections if s.instructor and s.credits]
            scheduled = {s.id for s in current.recommended.candidate.sections} if current else set()
            wanted = normalized_name(name).split()
            ranked = {}
            for section in sections:
                words = normalized_name(section.instructor).split()
                if len(words) < 2 or len(wanted) < 2 or words[0] != wanted[0]:
                    continue
                score = 1.0 if same_instructor(section.instructor, name) else SequenceMatcher(None, words[-1], wanted[-1]).ratio()
                if score >= .8:
                    ranked[section.instructor] = score
            names = sorted(ranked, key=lambda item: (-ranked[item], item))
            if not names or any(ranked[names[0]] - ranked[other] < .08 and not same_instructor(names[0], other)
                                for other in names[1:]):
                details["summary"] = "No unique published instructor matched the name supplied."
                return Message(message=f"I couldn’t uniquely match “{name}” to a published instructor. What course do they teach?")
            instructor = names[0]
            by_course = {}
            for section in sorted(sections, key=lambda item: (item.id not in scheduled, item.status != "open")):
                if same_instructor(section.instructor, instructor):
                    by_course.setdefault(section.course_id, section)
            selected = list(by_course.values())[:3]
            reviews = [r for r in source.reviews if r.section_id in {s.id for s in selected}]
            missing = [s for s in selected if all(r.section_id != s.id for r in reviews)]
            if missing and not source.demo:
                try:
                    async with asyncio.timeout(8), httpx.AsyncClient(timeout=5, follow_redirects=True) as client:
                        fetched, _ = await fetch_reviews(client, missing, per_pair_limit=2)
                        reviews.extend(fetched)
                except (TimeoutError, httpx.HTTPError):
                    pass
            details["summary"] = f"Matched {instructor} in the published sections and found {len(reviews)} course-specific reviews."
            full_name = " ".join(part.title() for part in normalized_name(instructor).split())
            lines = [f"{full_name} is listed for " + ", ".join(f"{s.course_id} ({s.title})" for s in selected) + "."]
            if not reviews:
                lines.append("I found no matched CULPA reviews for those courses, so I can’t assess their teaching or workload from student reports.")
            citations = {s.source.id: s.source for s in selected}
            for section in selected:
                matched = [review for review in reviews[:4] if review.section_id == section.id]
                if matched:
                    lines.append(f"{section.course_id}: {summarize_reviews(matched)}")
            for review in reviews[:4]:
                citations[review.source.id] = review.source
            return Message(message="\n".join(lines), citations=list(citations.values()))

    def email_context_for(message, plan, conversation):
        sections = plan.recommended.candidate.sections if plan else []
        named = mentioned_courses(message, sections)
        if not named and conversation.last_course and re.search(r"\b(?:it|that class|that course|my professor)\b", message, re.I):
            named = {conversation.last_course} & {section.course_id for section in sections}
        if len(named) == 1:
            section = next(section for section in sections if section.course_id in named)
            action = ("drop" if conversation.last_drop and conversation.last_drop.course_id == section.course_id
                      else None)
            return EmailContext(course_id=section.course_id, title=section.title,
                                instructor=section.instructor, action=action)
        if conversation.last_drop and not course_codes(message) and re.search(
            r"\b(?:the|this|that|my) professor\b|\b(?:him|her)\b", message, re.I
        ):
            return conversation.last_drop
        return None

    @api.post("/v1/chat/messages")
    async def chat(body: ChatInput, user: Student) -> ChatResult:
        check_request_scope(body.message)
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
        plan_source = None
        updates = {}
        drop_courses = []
        locked = None
        instructor_query = instructor_lookup(body.message, conversation.review_instructor) if inputs is None else None
        review_term = conversation.review_term
        if inputs is None and instructor_query is None and body.conversation_id:
            # Older threads may already contain an unanswered instructor follow-up.
            if INSTRUCTOR_REVIEW_FOLLOWUP.search(body.message):
                for preceding, _ in reversed(store.chat_turns(user, conversation_id)):
                    if previous_lookup := instructor_lookup(preceding.message):
                        instructor_query = instructor_lookup(body.message, previous_lookup[0])
                        review_term = requested_term(preceding.message)
                        break
                    if not INSTRUCTOR_REVIEW_FOLLOWUP.search(preceding.message):
                        break

        named_question = NAMED_PROFESSOR_QUESTION.search(body.message) if inputs is None and not instructor_query else None
        professor = (named_question["how"] or named_question["reviews"]) if named_question else None
        if professor and (course_codes(professor) or professor.split()[0].casefold() in {
            "this", "that", "my", "the", "a", "an", "all", "each", "every",
        }):
            named_question = professor = None
        query = body.message
        if conversation.last_course and not course_codes(query) and re.search(
            r"\b(?:it|that (?:class|course|one)|this (?:class|course)|its (?:professor|instructor))\b", query, re.I
        ):
            query = f"{query.rstrip(' ?.!')} ({conversation.last_course})"
        if named_question:
            query = re.sub(r"\b(?:also|and)\s*$", "", query[:named_question.start()].strip(), flags=re.I).strip(" .?!,;")
        compound_drop = False
        if inputs is None and EMAIL_DRAFT.search(query) and DROP_WITH_EMAIL.match(query):
            drop_clause = re.split(
                r"[.!?\n]|(?:[,;]|\band\b)\s+(?=(?:(?:and|then)\s+)?"
                r"(?:can you|could you|please|remove|delete|update|write|draft|compose)\b)",
                query, maxsplit=1, flags=re.I,
            )[0]
            if DROP_WITH_EMAIL.match(drop_clause) and not re.search(r"\b(?:calendar|e-?mail)\b", drop_clause, re.I):
                query = drop_clause
                compound_drop = True
        new_schedule = bool(inputs is None and NEW_PLAN.search(query.casefold()))
        course_instructor_question = COURSE_INSTRUCTOR_OPINION.search(query) if inputs is None else None
        discovery_topic = course_discovery_topic(query) if inputs is None else ""
        replacement_language = REPLACEMENT_ADVICE.search(query)
        suggesting_courses = bool(inputs is None and not course_instructor_question and not FRESH_PLAN.search(query)
                                  and (discovery_topic or COURSE_SUGGESTIONS.search(query) or CS_COURSE_QUESTION.search(query)
                                       or replacement_language and REPLACEMENT_QUESTION.search(query)))
        replacing_for_advice = bool(suggesting_courses and replacement_language)
        browsing_business = bool(inputs is None and BUSINESS_COURSE_BROWSE.search(query)
                                 and not course_codes(query) and not replacing_for_advice)
        if suggesting_courses:
            new_schedule = False
        professor_only = professor and not query
        removing_calendar = bool(inputs is None and re.search(
            r"\b(?:remove|delete)\b[^.!?]*\bfrom (?:my |the )?(?:google )?calendar\b", query, re.I,
        ))
        connection_question = bool(inputs is None and re.search(
            r"\b(?:calendar|gmail)\b", query, re.I,
        ) and re.search(r"\b(?:connected|connection status)\b", query, re.I))
        export_requested = bool(inputs is None and not suggesting_courses
                                and (CALENDAR_EXPORT.search(query) or removing_calendar))
        zone = ZoneInfo("America/New_York")
        local_date = datetime.now(zone).date()
        availability = availability_request(query, local_date) if inputs is None else None
        library_lookup = inputs is None and library_hours_question(query)
        drafting_requested = bool(inputs is None and EMAIL_DRAFT.search(query))
        policy_lookup = (policy_query(body.message, conversation.last_policy)
                         if inputs is None and not (drafting_requested or export_requested or compound_drop or replacing_for_advice) else None)
        registration_requested = bool(inputs is None and not (drafting_requested or export_requested)
                                      and not (new_schedule or suggesting_courses or policy_lookup) and REGISTRATION_QUESTION.search(query))
        viewing_saved = bool(inputs is None and SAVED_SCHEDULE.search(query) and not FRESH_PLAN.search(query))
        teaching_question = bool(inputs is None and INSTRUCTOR_QUESTION.search(query))
        instructor_opinion = bool(inputs is None and (INSTRUCTOR_OPINION.search(query) or course_instructor_question))
        comparing_workload = bool(inputs is None and WORKLOAD_COMPARISON.search(query))
        reviewing_professor = bool(inputs is None and not comparing_workload and (instructor_opinion or PROFESSOR_REVIEWS.search(query) or (
            conversation.awaiting_review_course and course_codes(query) and
            not re.search(r"\b(?:add|drop|delete|remove|replace|swap|change)\b", query, re.I)
        )))
        enrollment_question = re.search(
            r"^\s*(?:how|when) (?:do|can|should) i (?:drop|withdraw|register|enroll)\b", query, re.I,
        )
        personal_items = bool(re.search(
            r"\b(?:my|saved|upcoming|next)\b.{0,45}\b(?:deadlines?|office hours|assignments?)\b",
            query, re.I,
        ))
        follow_up_question = bool(re.match(r"^\s*(?:why|what|which|who|how|when|where|would|should|could i|does|is|can i)\b", query, re.I))
        academic_question = enrollment_question or re.search(
            r"^\s*(?:what (?:is|are|does)|who teaches|am i eligible|can i take|how (?:hard|difficult|demanding))\b", query, re.I,
        )
        read_action = (viewing_saved or reviewing_professor or export_requested or drafting_requested or professor_only or instructor_query
                       or registration_requested or academic_question or teaching_question or suggesting_courses
                       or availability or library_lookup or connection_question or follow_up_question or policy_lookup or comparing_workload
                       or browsing_business)
        dropping = bool(inputs is None and not read_action and not new_schedule and DROP_ACTION.search(query)
                        and not re.search(r"\b(?:don't|do not|should i|should we|if i)\b|\bfrom (?:my |the )?calendar\b", query, re.I))
        swap = None
        email_section = None
        already_dropped = False
        research_requested = False
        if inputs is None:
            with span("tool", "Find conversation or selected schedule") as details:
                if dropping or re.match(r"^\s*(?:please )?(?:add|remove|replace|swap)\b", query, re.I):
                    recent = selected_plan_for(user)
                if recent is None and conversation.plan_id:
                    recent = store.get("plans", user, conversation.plan_id)
                if recent is None:
                    recent = selected_plan_for(user)
                details["has_schedule_context"] = recent is not None
            current = (recent.selected or recent.result) if recent else None
            research_requested = bool(
                registration_requested or reviewing_professor or professor_only
                or (current and COURSE_WORKLOAD_QUESTION.search(query)
                    and mentioned_courses(query, current.recommended.candidate.sections))
                or (academic_question and not viewing_saved and not (
                    current and (re.match(r"^\s*who teaches\b", query, re.I)
                                 or re.search(r"\bmy (?:schedule|classes|courses)\b", query, re.I))
                ))
                or re.search(r"\b(?:search|look up|find online|check the web)\b", query, re.I)
            ) and not (export_requested or drafting_requested)
            local_changes = local_schedule_changes(query, current.recommended.candidate if current else None)
            if compound_drop and recent and recent.selected:
                sections = current.recommended.candidate.sections
                matches = mentioned_courses(query, sections)
                if not matches and requested_term(query) in (None, recent.inputs.term):
                    sections = previously_dropped_sections(user, recent)
                    matches = mentioned_courses(query, sections)
                    already_dropped = len(matches) == 1
                if len(matches) == 1:
                    email_section = next(s for s in sections if s.credits and s.course_id in matches)
            swap = COURSE_SWAP.search(query) if current and not read_action else None
            if swap and swap[0].casefold().startswith("change") and not (
                local_changes.get("excluded_courses") or re.search(r"\bone (?:class|course)\b", swap[1], re.I)
            ):
                swap = None
            try:
                intake_reply = bool(conversation.draft and not read_action and not MANAGE_PLAN.search(query.casefold())
                                    and not re.match(r"\s*(?:how|why|when|where|who|what)\b", query, re.I))
                classifier = router if new_schedule or intake_reply else ChatRouter(model="")
                intent = await classifier.classify(query, snapshot, conversation.draft,
                                                   has_selected_plan=recent is not None)
            except Exception as exc:
                logger.warning("Chat classification unavailable (%s)", type(exc).__name__)
                with span("skill", "Fall back to local chat routing"):
                    intent = await ChatRouter(model="").classify(query, snapshot, conversation.draft,
                                                                 has_selected_plan=recent is not None)
            if intent.action != "unsupported":
                if policy_lookup:
                    intent = intent.model_copy(update={"action": "research"})
                elif new_schedule:
                    intent = intent.model_copy(update={"action": "planning", "policy_ids": []})
                elif personal_items and not registration_requested:
                    intent = intent.model_copy(update={"action": "semester"})
                elif comparing_workload and current:
                    intent = intent.model_copy(update={"action": "semester"})
                elif research_requested or intent.action in {"research", "policy"}:
                    intent = intent.model_copy(update={"action": "research"})
                elif read_action or (not intake_reply and not (
                    current and (intent.action == "revise" or local_changes)
                )):
                    intent = intent.model_copy(update={"action": "semester"})
            if intent.action in {"planning", "revise"}:
                updates = intent.model_dump(include=set(REVISION_FIELDS), exclude_none=True)
                for field, value in local_changes.items():
                    if field not in REVISION_LIST_FIELDS or field not in updates:
                        updates[field] = value
            elif (intent.action != "unsupported" and not read_action
                  and local_changes and current and not FRESH_PLAN.search(query)):
                # An explicit local constraint can disambiguate a reported semester route.
                updates = local_changes
                intent = intent.model_copy(update={"action": "revise"})

        current_recommendation = (recent.selected or recent.result) if recent else None
        requested = requested_term(query) if intent else None
        if intent:
            requested = intent.term or (requested if requested != intent.graduation_term else None)
        another = bool(intent and intent.action == "revise" and ANOTHER_SCHEDULE.search(body.message))
        diversify = bool(intent and intent.action == "revise" and DIVERSIFY_SCHEDULE.search(body.message))
        revision = bool(current_recommendation and intent and intent.action in {"planning", "revise"}
                        and (updates or another or diversify) and requested in (None, recent.inputs.term)
                        and not new_schedule)
        if instructor_query and intent and intent.action != "unsupported":
            saved = await read_profile(user)
            review_source = recent.snapshot if recent else snapshot
            explicit_instructor = instructor_lookup(body.message)
            term = (requested_term(body.message) or (review_term if not explicit_instructor else None)
                    or (saved.term if saved else review_source.term))
            outcome = await instructor_course_answer(instructor_query, review_source, term)
            conversation.review_instructor, conversation.review_term = instructor_query[0], term
            conversation.awaiting_review_course = False
        elif policy_lookup and intent and intent.action != "unsupported":
            saved = await read_profile(user) if not policy_lookup.schools or not policy_lookup.term else None
            profile = recent.inputs if recent else conversation.profile
            schools = policy_lookup.schools or (schools_in(saved.school) if saved else ())
            if not schools and profile and (school := profile.profile.major.split("-", 1)[0]) in SCHOOLS:
                schools = (school,)
            term = policy_lookup.term or (saved.term if saved else profile.term if profile else None)
            policy_lookup = policy_lookup.model_copy(update={"schools": schools, "term": term})
            with span("agent", "Academic Research Agent"):
                outcome = policy_response(policy_lookup)
        elif library_lookup and not (drafting_requested or export_requested) and intent and intent.action != "unsupported":
            outcome = await library_hours_answer(query, today=local_date)
        elif browsing_business and not drafting_requested and intent and intent.action != "unsupported":
            active = selected_plan_for(user)
            profile = await current_profile_inputs(user, active.inputs if active else None)
            with span("agent", "Academic Research Agent"):
                outcome = research.business_courses(profile, active.selected if active else None,
                                                    active.snapshot if active else snapshot, requested)
        elif suggesting_courses and not drafting_requested and intent and intent.action != "unsupported":
            with span("agent", "Course Assistant") as details:
                outcome = await suggest_courses(user, query, discovery_topic, replacement=replacing_for_advice)
                details["summary"] = outcome.message
        elif connection_question:
            if re.search(r"\bgmail\b", query, re.I):
                connected = not guest_mode and store.get("calendar_connections", user, "gmail") is not None
                outcome = Message(message=f"Gmail is {'connected' if connected else 'disconnected'}.")
            else:
                readable = calendar_connected(user)
                writable = not guest_mode and store.get("calendar_connections", user, "calendar_write") is not None
                outcome = Message(message=(
                    f"Calendar availability is {'connected' if readable else 'disconnected'}. "
                    f"Calendar export is {'connected' if writable else 'disconnected'}."
                ))
        elif availability:
            with span("agent", "Course Assistant"), span("skill", "Read Google Calendar availability"):
                free, first_day, day_after = availability
                if first_day is None:
                    outcome = Message(message="Which dates should I check on your primary Google Calendar? Try “When am I free next week?”")
                elif guest_mode:
                    outcome = Message(message="Sign in and connect Calendar availability to check your Google Calendar.")
                else:
                    start = datetime.combine(first_day, time.min, zone)
                    end = datetime.combine(day_after, time.min, zone)
                    try:
                        blocks = await calendar.busy_between(user, start, end, ["primary"])
                    except CalendarUnavailable as exc:
                        outcome = Message(message=str(exc))
                    else:
                        outcome = Message(message=availability_message(free, start, end, blocks))
        elif registration_requested:
            with span("agent", "Academic Research Agent"), span("skill", "Look up published registration dates") as details:
                saved = await read_profile(user) if not requested else None
                term = requested or (saved.term if saved else recent.inputs.term if recent else snapshot.term)
                outcome = registration_answer(term)
                details["term"] = term
        elif swap and "excluded_courses" not in updates:
            outcome = Message(message="Which class should I replace? Give me its course code, and I’ll keep the other sections fixed.")
        elif already_dropped and intent.action != "unsupported":
            message = f"{email_section.course_id} is already out of your saved schedule."
            outcome = (Message(message=message) if guest_mode else Message(
                message=f"{message} Review the Calendar removal for that course below.",
                calendar_plan_id=recent.selected.plan_id, calendar_remove_course=email_section.course_id,
            ))
        elif compound_drop and (not recent or not recent.selected) and intent.action != "unsupported":
            outcome = Message(message="Select your current schedule so I can verify which class to drop.")
        elif dropping and not (intent and intent.action == "unsupported") and not (
            revision and len(set(updates.get("excluded_courses", [])) &
                             {s.course_id for s in current_recommendation.recommended.candidate.sections if s.credits}) == 1
        ):
            outcome = Message(message="Which class should I drop? Give me the course code from your current schedule.")
        elif revision:
            previous = current_recommendation.recommended.candidate
            outgoing = set(updates.get("excluded_courses", [])) & {s.course_id for s in previous.sections if s.credits}
            locked = None
            if (swap and len(outgoing) == 1) or (len(outgoing) == 1 and re.search(r"\b(?:drop|remove|delete)\b", body.message, re.I)):
                locked = frozenset(s.id for s in previous.sections if s.course_id not in outgoing)
                updates["course_count"] = count_courses(previous.sections) - (0 if swap else 1)
                if dropping and not swap and recent.selected:
                    drop_courses = sorted(outgoing)
            elif re.search(r"\badd\b", query, re.I) and (updates.get("course_count") or 0) > count_courses(previous.sections):
                locked = frozenset(s.id for s in previous.sections)
            count = updates.get("course_count")
            adding_cs = bool(locked is not None and CS_ADDITION.search(query))
            swapping_for_cs = bool(locked is not None and swap and swap[2] and CS_REPLACEMENT.search(swap[2]))
            focus = RevisionFocus(
                courses=tuple(updates.get("preferred_courses", [])), interests=tuple(updates.get("interests", [])),
                instructors=tuple(updates.get("preferred_instructors", [])),
                styles=tuple(updates.get("preferred_teaching_styles", [])),
                workload=updates.get("preferred_workload"),
                min_departments=(len({section.course_id.split()[0] for section in previous.sections
                                      if section.credits}) + 1 if diversify else None),
                excluded_candidate=previous.id if another else None,
                locked_sections=locked,
                require_cs_change=adding_cs or swapping_for_cs,
            )
            with span("agent", "Course Assistant") as details:
                details["updated_fields"] = sorted(updates)
                details["summary"] = (
                    "Checked the current plan and earlier candidates before scheduling again. "
                    "Kept the existing profile and applied the requested changes."
                )
            latest_inputs = await current_profile_inputs(user, recent.inputs)
            profile_data = latest_inputs.profile.model_dump()
            if updates.get("preferred_workload") and count is None:
                profile_data["course_count"] = None
            for included, excluded, normalize in (
                ("preferred_courses", "excluded_courses", lambda code: "".join(code.upper().split())),
                ("preferred_instructors", "excluded_instructors", normalized_name),
            ):
                for field, opposite in ((included, excluded), (excluded, included)):
                    requested_values = {normalize(value) for value in updates.get(opposite, [])}
                    if requested_values:
                        profile_data[field] = [value for value in profile_data[field] if normalize(value) not in requested_values]
            for field in (*REVISION_LIST_FIELDS, "avoid_weekdays"):
                if updates.get(field):
                    updates[field] = list(dict.fromkeys([*profile_data[field], *updates[field]]))
            if count is not None and not 1 <= count <= 10:
                outcome = Blocked(codes=["INVALID_COURSE_COUNT"], message="Request between 1 and 10 academic courses.")
            else:
                try:
                    profile = type(recent.inputs.profile).model_validate({**profile_data, **updates})
                except ValueError:
                    outcome = Blocked(codes=["INVALID_PREFERENCES"],
                                      message="Check the requested credit limits, time window, and preference values.")
                else:
                    inputs = recent.inputs.model_copy(update={"profile": profile})
                    with span("skill", "Check existing candidates or delegate a verified schedule change"):
                        outcome, plan_source = await revise_plan(user, inputs, recent, current_recommendation,
                                                                 conversation.prior_plan_ids, focus, pure_drop=bool(drop_courses))
                    if drop_courses and isinstance(outcome, ScheduleResult):
                        calendar_note = (
                            " Sign in and connect Google Calendar to update its meetings."
                            if guest_mode else
                            " The planner will also remove its exported meetings from your connected Google Calendar."
                            if not outcome.demo and store.get("calendar_connections", user, "calendar_write") else ""
                        )
                        completed = set(inputs.profile.completed_courses)
                        before = requirement_assignment(plan_source.requirements, completed,
                                                        [s.course_id for s in previous.sections if s.credits])
                        after = requirement_assignment(plan_source.requirements, completed,
                                                       [s.course_id for s in outcome.recommended.candidate.sections if s.credits])
                        lost = {plan_source.requirements[index].source.title for index, slot in before.keys() - after.keys()}
                        degree_note = f" This leaves {', '.join(sorted(lost))} outstanding in the loaded rules." if lost else ""
                        outcome.revision_note = (
                            f"Confirm to drop {', '.join(drop_courses)} from your saved plan.{degree_note}{calendar_note} "
                            "Use Vergil to change your official enrollment."
                        )
                    if adding_cs and isinstance(outcome, Blocked):
                        outcome.suggested_change = (
                            f"Your plan uses {previous.credits:g} of {profile.max_credits:g} allowed credits. "
                            "You can ask to swap one class for a CS course while keeping your other sections fixed."
                        )
                    elif focus.require_cs_change and isinstance(outcome, ScheduleResult):
                        added = next(s for s in outcome.recommended.candidate.sections if s.credits and s.id not in locked)
                        previous_note = outcome.revision_note or ""
                        label = "addition" if adding_cs else "replacement"
                        outcome.revision_note = (f"Suggested {label}: {added.course_id} · {added.title} ({added.credits:g} credits). "
                                                 f"Your existing sections stay fixed. {previous_note}").strip()
        elif (intent and intent.action == "revise" and current_recommendation and not FRESH_PLAN.search(body.message)
              and requested in (None, recent.inputs.term)):
            outcome = Message(message="Tell me what to change, such as adding a course, choosing a professor, or keeping Fridays free.")
        elif intent is not None:
            if intent.action in {"planning", "revise"} or updates:
                with span("agent", "Preferences Intake", context={"draft_fields_present": sorted(conversation.draft)}) as agent:
                    with span("tool", "Read saved planning profile") as details:
                        saved = await read_profile(user)
                        details["profile_found"] = saved is not None
                        agent["summary"] = (
                            "Read the saved planning profile and applied explicit chat overrides."
                            if saved is not None else "No saved planning profile was found. Used details from this conversation."
                        )
                    explicit = requested
                    if not explicit and UNSPECIFIED_TERM.search(body.message):
                        conversation.draft = {**conversation.draft, **updates}
                        conversation.draft.pop("term", None)
                        conversation.draft.setdefault("min_credits", 12)
                        outcome = NeedsInput(fields=["term"], message="Which term should I plan for? For example, Spring 2027.")
                        agent["summary"] = "Asked for a specific target term before generating a schedule."
                    elif saved is not None:
                        if not explicit and "completed_courses" not in conversation.draft and not FRESH_PLAN.search(body.message):
                            explicit = conversation.draft.get("term")
                        outcome = saved.to_plan_input()
                        if outcome is None:
                            outcome = Blocked(codes=["UNSUPPORTED_PROGRAM"], message=(
                                f"I couldn’t match “{saved.major}” at “{saved.school}” for the selected degree level. "
                                "Check the school, degree level and program name. Graduate planning currently covers "
                                "Columbia Engineering’s Applied Mathematics MS."
                            ))
                        else:
                            with span("skill", "Use saved profile"):
                                fields = {"year", "completed_courses", "graduation_term", "interests", "goals",
                                          "preferred_courses", "preferred_instructors", "preferred_teaching_styles",
                                          "min_credits", "max_credits"}
                                changes = {**intent.model_dump(include=fields, exclude_none=True), **updates}
                                try:
                                    profile = type(outcome.profile).model_validate({**outcome.profile.model_dump(), **changes})
                                    if ((use_live or not snapshot.demo) and profile.year >= 2
                                            and profile.major.endswith(("-CS-BS", "-CS-BA"))
                                            and not profile.completed_courses and intent.completed_courses is None):
                                        conversation.draft = {"term": explicit or saved.term}
                                        outcome = NeedsInput(fields=["completed_courses"], message=(
                                            "Which courses have you already completed? I’ll use them to check which CS "
                                            "courses you can take this term. If you have no completed courses, say “none”."
                                        ))
                                        agent["summary"] = "Asked for course history before checking Computer Science prerequisites."
                                    else:
                                        inputs = outcome.model_copy(update={"term": explicit or saved.term, "profile": profile})
                                except ValueError:
                                    outcome = Blocked(codes=["INVALID_PREFERENCES"], message="Check your academic year and credit range.")
                    else:
                        defaults = {"term": snapshot.term, "min_credits": 12, "max_credits": 18}
                        if explicit:
                            intent = intent.model_copy(update={"term": explicit})
                        with span("skill", "Collect planning inputs", context={"required_fields": list(intake.required)}) as details:
                            conversation.draft, outcome = intake.draft(intent, {**defaults, **conversation.draft, **updates})
                            details["missing_fields"] = getattr(outcome, "fields", [])
                            if isinstance(outcome, NeedsInput):
                                agent["summary"] += " Asked for " + ", ".join(field.replace("_", " ") for field in outcome.fields) + "."
                        if isinstance(outcome, PlanInput):
                            inputs = outcome
            elif intent.action == "unsupported":
                outcome = Message(message=CHAT_REFUSAL)
            elif intent.action == "research":
                with span("tool", "Read academic research context") as details:
                    research_plan = (recent.selected or recent.result) if recent else None
                    research_profile = await current_profile_inputs(user, recent.inputs if recent else conversation.profile)
                    research_snapshot = recent.snapshot if recent else snapshot
                    details["has_schedule_context"] = research_plan is not None
                if reviewing_professor or (research_plan and COURSE_WORKLOAD_QUESTION.search(query)
                                           and mentioned_courses(query, research_plan.recommended.candidate.sections)):
                    named_codes = set(course_codes(body.message))
                    in_plan = {section.course_id for section in research_plan.recommended.candidate.sections} if research_plan else set()
                    if research_plan and (not named_codes or named_codes <= in_plan):
                        with span("agent", "Academic Research Agent"):
                            outcome = await professor_reviews(body.message, research_plan, conversation)
                    else:
                        outcome = await research.course_reviews(body.message, research_snapshot)
                else:
                    outcome = await research.answer(
                        question=query, snapshot=research_snapshot, profile=research_profile,
                        policy_ids=intent.policy_ids, model=router.model,
                        explicit_search=bool(re.search(r"\b(?:search|look up|find online|check the web)\b", query, re.I)),
                    )
                outcome = outcome or Message(message=(
                    "I couldn't verify an answer from the available Columbia academic sources. "
                    "Try naming a course, term, or policy."
                ))
            else:
                with span("agent", "Course Assistant", context={"has_selected_plan": recent is not None}) as agent:
                    with span("tool", "Read student semester context") as details:
                        events = store.for_owner("events", user)
                        active = selected_plan_for(user) if conversation.plan_id else recent
                        about_proposal = conversation.plan_id and PROPOSAL_REFERENCE.search(query)
                        context_plan = (recent if about_proposal else active) or recent
                        current_plan = (context_plan.selected or context_plan.result) if context_plan else None
                        course_snapshot = context_plan.snapshot if context_plan else snapshot
                        current_profile = await current_profile_inputs(
                            user, context_plan.inputs if context_plan else conversation.profile,
                        )
                        if current_plan is None and cloud_students and catalog:
                            current_plan = await run_in_threadpool(cloud_operation, catalog.latest_selected_schedule, user)
                        details.update(has_schedule_context=current_plan is not None, semester_items=len(events))
                    with span("skill", "Give grounded semester guidance") as details:
                        outcome = (None if drafting_requested or (
                            follow_up_question and not comparing_workload
                            and re.search(r"\b(?:requirement|count toward|graduat|trade.?off|compare)\w*\b", query, re.I)
                        ) else assistant.answer(
                            message=query, profile=current_profile, plan=current_plan, events=events,
                        ))
                        if viewing_saved:
                            saved = await selected_plan(Response(), user)
                            if saved is None:
                                outcome = Message(message="You don’t have a saved schedule yet. Generate one and select it to make it your current schedule.")
                            else:
                                outcome = assistant.saved_schedule(saved)
                        elif teaching_question or instructor_opinion:
                            target_term = requested_term(query)
                            term_matches = not target_term or course_snapshot.term == target_term
                            matching_plan = current_plan if term_matches and (not target_term or context_plan) else None
                            scheduled = matching_plan.recommended.candidate.sections if matching_plan else []
                            if (live_planner and current_profile and not mentioned_courses(query, scheduled)
                                and (not term_matches or not mentioned_courses(query, course_snapshot.sections))
                                and (course_codes(query) or course_instructor_question)):
                                try:
                                    async with asyncio.timeout(10):
                                        course_snapshot = await live_planner.load_snapshot(current_profile.model_copy(
                                            update={"term": target_term or current_profile.term},
                                        ))
                                except (TimeoutError, SourceUnavailable, httpx.HTTPError):
                                    pass
                            if not target_term or course_snapshot.term == target_term:
                                outcome = await professor_reviews(
                                    query, matching_plan, conversation, catalog=course_snapshot,
                                    include_reviews=instructor_opinion or reviewing_professor,
                                )
                            else:
                                outcome = Message(message=f"I don’t have verified instructor listings for {target_term} in this schedule context.")
                        elif reviewing_professor:
                            outcome = await professor_reviews(body.message, current_plan, conversation)
                        elif (current_plan and not comparing_workload and COURSE_WORKLOAD_QUESTION.search(query)
                              and mentioned_courses(query, current_plan.recommended.candidate.sections)):
                            outcome = await professor_reviews(query, current_plan, conversation)
                        elif export_requested and guest_mode:
                            outcome = Message(message="Sign in to preview and export your schedule to Google Calendar.")
                        elif export_requested:
                            selected = await selected_plan(Response(), user)
                            if selected is None or selected.plan.demo:
                                outcome = Message(message="Select a verified schedule first. Then ask me to open its Google Calendar preview.")
                            elif removing_calendar:
                                record = selected_plan_for(user)
                                sections = selected.plan.recommended.candidate.sections + previously_dropped_sections(user, record)
                                codes = mentioned_courses(query, sections)
                                if len(codes) != 1:
                                    outcome = Message(message="Which course’s meetings should I remove from Google Calendar? Give me its course code.")
                                else:
                                    outcome = Message(message="Review the planner meetings to remove from Google Calendar.",
                                                      calendar_plan_id=selected.plan.plan_id,
                                                      calendar_remove_course=next(iter(codes)))
                            else:
                                outcome = Message(message="Review the class meetings to add or remove before confirming the Google Calendar update.",
                                                  calendar_plan_id=selected.plan.plan_id)
                        elif drafting_requested:
                            context = email_context_for(query, current_plan, conversation)
                            dropping = bool(re.search(r"\b(?:drop|dropping|withdraw|withdrawing)\b", query, re.I))
                            if context and dropping:
                                context = context.model_copy(update={"action": "drop"})
                            if context and context.action == "drop":
                                purpose = f"Tell the listed instructor that I plan to drop {context.course_id} ({context.title})."
                            elif re.fullmatch(r"\s*(?:can you )?(?:draft|write|compose)\s+(?:an?\s+)?(?:email|e-mail)"
                                              r"(?:\s+to\s+my\s+.+?\s+professor)?[.!?]*\s*", query, re.I):
                                purpose = None
                            else:
                                purpose = query[:1200]
                            example = (drop_email_example(f"{context.course_id} ({context.title})", context)
                                       if context and context.action == "drop" else None)
                            outcome = Message(message="", show_email_composer=True, email_example=example,
                                              email_context=context, email_purpose=purpose)
                        elif not professor_only and outcome is None and current_plan:
                            outcome = assistant.degree_answer(query, current_profile, current_plan, course_snapshot)
                            if outcome is None and router.model:
                                outcome = await contextual_guidance(
                                    router.model, query, current_plan, current_profile, course_snapshot,
                                    alternate=(recent.result if recent and current_plan.plan_id != recent.result.plan_id else None),
                                )
                        outcome = outcome or assistant.default_reply()
                        details["citation_ids"] = [source.id for source in outcome.citations]
                        agent["summary"] = (
                            f"Answered with {'a saved or proposed schedule' if current_plan else 'no local schedule'}, "
                            f"{len(events)} saved semester items, and {len(outcome.citations)} citations. "
                            f"Sources: {', '.join(dict.fromkeys(s.title for s in outcome.citations)) or 'none'}."
                        )
        if inputs is not None and not revision:
            outcome, plan_source = await build_plan(user, inputs)

        follow_up = None
        if professor:
            review_source = plan_source or (recent.snapshot if recent else snapshot)
            with span("agent", "Academic Research Agent"):
                review_answer = await named_professor_reviews(professor, review_source, current_recommendation)
            if professor_only:
                outcome = review_answer
            else:
                follow_up = review_answer
        if drop_courses and isinstance(outcome, ScheduleResult) and not compound_drop:
            email_section = next(section for section in current_recommendation.recommended.candidate.sections
                                 if section.course_id == drop_courses[0] and section.credits)
        if (compound_drop or (email_section and drop_courses)) and intent.action != "unsupported":
            context = (EmailContext(course_id=email_section.course_id, title=email_section.title,
                                    instructor=email_section.instructor, action="drop") if email_section else None)
            course = (f"{context.course_id} ({context.title})" if context else
                      " ".join(DROP_WITH_EMAIL.match(query)["course"].split()).strip(" ,;")[:120])
            course = course or "[course name]"
            if not context:
                course = course[0].upper() + course[1:]
            instruction = "Edit the draft, enter the professor’s email address, and review it before sending."
            if guest_mode:
                instruction = "You can edit this draft here. Google Calendar updates and Gmail sending require a connected, signed-in account."
            follow_up = Message(
                message=instruction,
                show_email_composer=True,
                email_context=context,
                email_example=drop_email_example(course, context, already_dropped=already_dropped),
                email_purpose=(f"Tell the listed instructor that I {'have dropped' if already_dropped else 'plan to drop'} {course}."),
            )

        if (follow_up is None and not drafting_requested and inputs is None and follow_up_question
                and isinstance(outcome, Message) and re.search(
                    r"\b(?:should i (?:drop|withdraw)|am i eligible|can i (?:drop|withdraw)|"
                    r"will .{1,80} count toward|do i need (?:an? )?(?:exception|permission))\b", query, re.I
                )):
            context = email_context_for(query, current_recommendation, conversation)
            major = recent.inputs.profile.major if recent else None
            recipient = "mef2@columbia.edu" if major == "SEAS-MECE-BS" else (
                "csa@columbia.edu" if major and major.startswith(("CC-", "SEAS-")) else None
            )
            codes = course_codes(query)
            code = context.course_id if context else codes[0] if len(codes) == 1 else None
            question = " ".join(query.split())[:800]
            contact = (Citation(id="mece-advising", kind="policy", title="Mechanical Engineering undergraduate advising",
                                url="https://www.me.columbia.edu/academics/undergraduate/advising")
                       if major == "SEAS-MECE-BS" else None)
            follow_up = Message(
                message="If this affects your degree progress or enrollment, you can ask your advisor to confirm.",
                show_email_composer=True, email_to=recipient, citations=[contact] if contact else [],
                email_example=EmailContent(
                    subject=f"Question about my semester plan{f' · {code}' if code else ''}",
                    body=(f"Hello,\n\nI’m reviewing my semester plan and would appreciate your guidance. "
                          f"{question} Could you confirm how this would affect my degree requirements or enrollment?"
                          "\n\nThank you,\n[Your name]"),
                ),
            )

        with store.transaction():
            earlier = store.get("messages", user, body.client_message_id)
            if earlier is not None:
                return replay(body, earlier)
            current = store.get("conversations", user, conversation_id)
            if current is not None and current.revision != conversation.revision:
                raise HTTPException(409, "Another message updated this conversation. Try again.")
            if inputs is not None:
                persist_plan(user, inputs, outcome, plan_source, drop_courses=drop_courses,
                             drop_from=(recent.selected.plan_id, recent.revision) if drop_courses else None,
                             locked_from=(recent.selected.plan_id, recent.revision)
                             if locked and recent and recent.selected and not drop_courses else None,
                             locked=locked or ())
                if isinstance(outcome, ScheduleResult):
                    removed = ([section for section in current_recommendation.recommended.candidate.sections
                                if section.course_id not in {item.course_id for item in outcome.recommended.candidate.sections}]
                               if revision else [])
                    conversation.last_drop = (EmailContext(course_id=removed[0].course_id, title=removed[0].title,
                                                           instructor=removed[0].instructor, action="drop")
                                              if len(removed) == 1 else None)
                    if revision:
                        previous_id = current_recommendation.plan_id
                        conversation.prior_plan_ids = list(dict.fromkeys(
                            [previous_id, *conversation.prior_plan_ids]
                        ))[:4]
                    else:
                        conversation.prior_plan_ids = []
                    conversation.plan_id = outcome.plan_id
                    conversation.profile = inputs
                    conversation.draft = {}
                    conversation.review_course = None
                    conversation.awaiting_review_course = False
            codes = set(course_codes(query))
            if not codes and current_recommendation is not None:
                codes = mentioned_courses(query, current_recommendation.recommended.candidate.sections)
            if len(codes) == 1:
                conversation.last_course = next(iter(codes))
            elif isinstance(outcome, ScheduleResult) and not revision:
                conversation.last_course = None
            conversation.last_policy = policy_lookup if intent and intent.action != "unsupported" else None
            conversation.revision += 1
            store.put("conversations", user, conversation_id, conversation)
            response = ChatResult(conversation_id=conversation_id, message_id=body.client_message_id, result=outcome, follow_up=follow_up)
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
            if action in {"repair", "selection", "one-shot", "evaluate", "calendar-export", "calendar-cleanup"}:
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
                try:
                    store.put("traces", trace.owner, trace.run_id, report)
                except psycopg2.Error:
                    logger.warning("Supabase could not save a copy of trace %s.", trace.run_id)
                if trace_dir is not None:
                    try:
                        write_trace(trace_dir, report)
                    except OSError:
                        logger.warning("Could not save trace file for run %s. The database copy may still be available.", trace.run_id)

    if guest_mode:
        @api.middleware("http")
        async def guest_access(request: Request, call_next):
            path = request.url.path
            if (path.startswith(("/v1/gmail/", "/v1/calendar/", "/v1/email-drafts"))
                    or path.endswith(("/calendar-export", "/calendar-cleanup")) or path == "/v1/catalog/courses/refresh"):
                return JSONResponse({"detail": "This action is unavailable in guest mode."}, status_code=403)
            if request.method not in {"GET", "HEAD", "OPTIONS"} and request.headers.get("Sec-Fetch-Site") == "cross-site":
                return JSONResponse({"detail": "Open the planner to make changes."}, status_code=403)
            response = await call_next(request)
            if path.startswith("/v1/"):
                response.headers["Cache-Control"] = "private, no-store"
            return response

    return api


load_settings()
hosted_guest = os.getenv("VERCEL") == "1" and os.getenv("PLANNER_HOSTED_SIGN_IN") != "1"
app = create_app(db_path=os.getenv("PLANNER_DB_PATH", DEFAULT_DB),
                 trace_dir=None if os.getenv("VERCEL") == "1" else os.getenv("PLANNER_TRACE_DIR", DEFAULT_TRACE_DIR),
                 live=True, cloud_students=not hosted_guest, guest_mode=hosted_guest)
