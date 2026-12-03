# Semester Planner AI backend implementation plan

Start with one complete chat flow for Columbia SEAS Computer Science BS students. A student can describe their goals, answer follow-up questions, and receive one validated recommendation with a score breakdown and sources. They can approve it and later ask the assistant to repair it. FastAPI owns the planning workflow, and the React client renders structured results.

The workspace had no application files when reviewed. The plan assumes Spring 2027 as the initial target and treats the attached functional spec as the proposed behavioral baseline, the longer design as architecture and evaluation context, and the short plan as integration notes. The choices below resolve conflicts for planning purposes.

## Design review and proposed decisions

| Issue | Proposed decision |
| --- | --- |
| The short plan calls for a Validator Agent, while the architecture calls for a validator tool. | Implement a pure Python validator shared by generation, repair, and all three evaluation methods. Return typed failures for prerequisites, credits, linked sections, overlaps, availability, and student hard constraints. Keep prerequisite and meeting-time unknowns outside validated results and explain them. |
| Teacher ranking cuts the pool before the overall rubric sees it. | Scheduling produces up to ten proposals. Validation removes infeasible schedules. Teacher attaches context to every survivor. Evaluation scores every survivor and chooses one. This replaces the three-options requirement in FR3 and FR9. |
| The rubric assumes CULPA provides a numeric rating. | CULPA documents review and workload text and professor distinctions. Define a versioned rubric for extracting instructor fit and workload evidence, with review IDs and coverage. Use an explicit missing score and a consistent fallback for missing evidence, never an invented star rating. Use the same fallback across methods and expose which components contributed. [CULPA API](https://culpa-team.github.io/api/#reviews) |
| The spec collects min/max credits but also suggests 12 credits and 4–6 courses. | Ask for a credit range as specified in FR1. Enforce that range and any separately verified program rules. Treat 4–6 courses as a suggested preference until confirmed as policy. Use the student's chosen hard vs. soft tradeoffs, with degree urgency derived from requirements remaining and terms left. |
| Design notes mention updating schedules and arranging calendar blocks. | Keep suggested changes inside the app. A confirmed external change can mark a saved plan as needing review. The student approves a specific repair before it replaces their saved selection. Calendar access is read-only. |
| The short plan benchmarks five majors while the spec limits v1 to one. | Benchmark SEAS CS first. Expand the study as additional majors get versioned degree rules and verified fixtures. FR10 has a heading but no procedure. Use the benchmark in milestone 6 as its proposed definition. Treat bracketed targets as proposed targets. |

The real data dependencies are the remaining open questions. The Registrar documents a course feed, but the target-term payload could not be verified during this review. Check whether it supplies usable linked-section IDs or linkage clues, effective meeting dates, credits, approval requirements, and reliably timestamped status. Confirm the supported catalog years, tracks, and handling of transfers, exemptions, or in-progress courses with the degree-rule source owner. Verify access to a current, permitted CULPA snapshot. The first slice can use labeled fixtures and manual availability while these checks run. [Columbia Registrar course feed](https://opendataservice.columbia.edu/doc)

## Ownership and integration contract

| Owner | Responsibility |
| --- | --- |
| AI/backend | FastAPI, Pydantic models, OpenAI Agents SDK orchestration, scheduling and validation, scoring, data normalization, semester workflows, approval endpoints, and evaluation. Own the server adapters for calendar and mail as those features come online. |
| Frontend/database | React interface, Google sign-in through Supabase Auth, Supabase migrations and policies, and rendering chat results and approval cards. |
| Shared | Agree on OpenAPI and representative JSON fixtures, database shapes, ownership rules, and a dev project with two test users. Agree who configures the separate Google consent flows and where the API and jobs will run before enabling live integrations. |

React sends its Supabase **access token** as a bearer token. FastAPI validates it with the configured Supabase project and uses the verified user ID. FastAPI uses user scoped repositories for normal reads and writes. Supabase enforces ownership with row level security and explicit grants on exposed tables. Keep approval audit and token storage internal. Background jobs use restricted server credentials with explicit ownership checks. Never use email or a client supplied user ID as the authorization key. [Supabase JWTs](https://supabase.com/docs/guides/auth/jwts) · [Supabase RLS](https://supabase.com/docs/guides/database/postgres/row-level-security)

Agree on logical records for profiles, conversations/messages, snapshots and source records, plan runs and candidates, plan selections, semester items, feedback, pending actions and audit events. Each planning run records input/profile revision, snapshot ID, and scoring version so results can be reproduced. Use a SQLite repository locally and a test identity in the automated test harness until Supabase is ready. Production authentication always requires a valid token.

### Target HTTP contract

| Endpoint | Contract |
| --- | --- |
| `POST /v1/chat/messages` | Accepts `message`, `client_message_id`, and optional `conversation_id`. Returns the conversation and message IDs with typed results for quick turns, or `202` with a run ID when planning starts. |
| `GET /v1/runs/{run_id}` | Returns `queued`, `running`, `succeeded`, or `failed` and a typed result or error. Use polling initially and keep the same result types if streaming is added. |
| `POST /v1/plans` and `GET /v1/plans/{plan_id}` | Start a plan from structured inputs, or load a plan with its current selection and conflicts. The chat route calls the same planning service. |
| `POST /v1/plans/{plan_id}/selection` | Accepts a candidate ID, expected plan revision, and idempotency key. Rechecks current inputs and records the user's selection. A stale revision returns a conflict and updated review state. |
| `POST /v1/semester/events` | Accepts a structured change or semester item and calls the same workflow as chat. Returns acknowledgments, conflicts, or a proposed repair. |
| `POST /v1/actions/{action_id}/approve` | Applies the exact action revision displayed to the user. Rechecks ownership and state, records approval, and deduplicates retries. Use for email and other proposals that require confirmation. |

Use a tagged result union such as `message`, `needs_input`, `schedule_result`, `blocked`, `approval_required`, and `semester_update`. Provide stable error codes and supported recovery steps. The single recommendation carries a candidate ID, course/section IDs, meeting times, credit totals, score components and coverage, warnings, and typed citations. Approval cards carry an action ID, version, and exact preview. Each chat message and planning run has an idempotency key scoped to its owner. Store asynchronous runs durably before returning a run ID, with bounded execution and safe retry after worker failures.

## Implementation milestones

1. **Publish the shared contract and fixtures.** Define request and response schemas, the profile and snapshot shapes, auth boundary, and dev configuration. Give React example results for incomplete intake, queued planning, one recommendation, no feasible schedule, and approval or stale state. Mark fixture data as demo data.
2. **Build the planner before wiring the model.** Normalize courses, requirement rules, prerequisite expressions, section bundles, and meeting intervals into a frozen term snapshot. Build deterministic search, canonical section ID deduplication, and the shared validator. Test credit bounds, prerequisite AND/OR and unknowns, linked labs, date and time zone handling, conflicting busy blocks, and stale or incomplete data. If there is no result, test proposed relaxations with the same validator before claiming they help. Distinguish a completed search from one that hit its budget. Implement minimal repair by prioritizing fewer changes to existing courses and then sections before normal ranking.
3. **Build the agentic chat and planning workflow.** Triage routes to Preference intake/clarification or Semester Assistant. Scheduling invokes the Python planner, Teacher interprets review evidence into a typed schema, and Evaluation applies the deterministic rubric and generates explanations from validated records. Store confirmed profile facts separately from chat summaries. Bound tool calls and model turns, validate each structured output, and retry a transient model error once. Keep imported text untrusted and verify all cited IDs against the run snapshot. Wire the fixture backend to React first and swap in the Supabase adapter when the agreed schema and policies are available.
4. **Add semester workflows and approval gates.** Support course questions, recorded feedback, office hours and deadlines, and draft email. Show proposed schedule repairs and validate them again before committing against the current revision. Require explicit approval of proposed side effects. For a direct structured submission, the confirm action can approve the exact contents in the same request. Store factual changes and feedback separately from inferred soft preferences, and show how preference updates affect later recommendations.
5. **Add live data and optional Google services.** Import a versioned Registrar snapshot and a dated review evidence snapshot. Add Calendar FreeBusy with separate consent from sign-in, encrypted server-side credentials, and a manual fallback when consent or availability data is missing. Start with the primary calendar and verify any additional scopes for a calendar picker. Pass only busy intervals to scheduling. Keep email drafts in the app and use `gmail.send` only after the student approves the final recipients, subject, and body. Deduplicate sends and reconcile ambiguous provider outcomes before retrying. Add opt-in check-ins and deadline reminders and an add/drop section recheck job using durable records and explicit notification rules. Introduce Redis only if a measured need warrants it. [Calendar FreeBusy](https://developers.google.com/workspace/calendar/api/v3/reference/freebusy/query) · [Gmail scopes](https://developers.google.com/workspace/gmail/api/auth/scopes)
6. **Run integration and evaluation gates.** Verify both users can plan with their own data and cannot read or approve each other's records. Exercise stale plan and draft revisions, duplicate approvals, missing consent, no feasible result, and provider outages. Compare multi-agent, single-agent, and rules-only approaches using identical profiles, frozen data, hard validators, review evidence, and a fixed scoring version. Report valid-plan coverage, best feasible score, mean feasible score, distinct alternatives, blind pairwise preference, latency, and cost. Keep no-result profiles in the denominators. Use equal presentation and randomized order in the human study. Track the spec's provisional targets, including 100% valid displayed schedules, at least 95% coverage on known feasible profiles, a 20-explanation citation audit, and provisional planning limits of 30 seconds median, 90 seconds at the 95th percentile, under $0.10 per run, and at most 15 model calls. Record timing, token counts, stage outcomes, and rejection reasons without storing raw student content in operational traces.

The first demo is a complete flow from chat intake to a chosen schedule using a frozen fixture and manual blocks. It should also show one infeasible profile with an actionable blocker and one section change that produces a repair proposal the student can approve.


## Implemented backend and integration notes

Run `python -m pip install -e .` and `python -m uvicorn planner.api:app` in a fresh Python environment. The running server serves OpenAPI at `/openapi.json` and an interactive contract at `/docs`. Run `python -m unittest discover -s tests -v` to verify the fixture flows.

Set `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` to the same project React uses, and set `PLANNER_CORS_ORIGINS` to the allowed frontend origins. The backend verifies bearer tokens through that project's Auth user endpoint. Tests override the authentication dependency to exercise the workflow with separate identities. The app reads the local `.env` and accepts either `OPENAI_API_KEY` or `OPENAI_KEY`. With a key present the default model is `gpt-4.1-mini`. Override it with `PLANNER_OPENAI_MODEL`. With no model configured, use structured `plan_input` and built-in semester routing. Set `PLANNER_SNAPSHOT_FILE` to load an approved snapshot JSON. Normal planning fetches live data. The bundled synthetic data is selected explicitly with `--demo-plan`.

### API changes in this implementation

- `POST /v1/plans` and `POST /v1/chat/messages` return results synchronously for the current bounded fixture workflow. A durable run API remains planned for slower providers.
- `schedule_result.recommended` holds one candidate with context, scores, citations, and rationale. `generated_count`, `validated_count`, and `search_limited` describe what was evaluated. A search cutoff never implies that the student's wider catalog has no feasible schedule.
- `POST /v1/plans/{plan_id}/repair` takes a versioned change request and returns `pending_repair` alongside the still active selection. The existing selection endpoint applies the reviewed proposal. The explicit approval covers only the internal plan.
- The Semester Agent uses the student's selected plan, planning priorities, confirmed semester items, and an allowlisted policy index. It can summarize the saved load, surface stored deadlines and office hours, and direct exceptions to an advisor. Structured event calls save feedback, logistics, or an app-local email draft. Feedback-based ranking and notifications remain planned. A separate typed email API drafts with OpenAI and sends through Gmail after explicit approval.
- The model produces a typed routing and intake result with no write tools. The Scheduler, Validator, Teacher, and Evaluation stages run in code. The rubric uses covered requirement credits, explicit soft preferences, verified CULPA stars, and workload evidence when available. Absent components are null and available weights are normalized. Degree coverage is partial, so this is an estimate. The Semester Agent serves curated source text and deterministic guidance.
- SQLite persists plans, selections and approval receipts, semester items, conversations, messages, and traces locally. Supabase persistence and production audit policy remain planned.

The harness uses role-scoped inputs and outputs from Lectures 05–07, keeps evidence separate from authority as discussed in Lectures 02, 08 and 10, and uses bounded execution and per-stage checks as described in Lectures 03, 07 and 09.

### Terminal testing

From the repository root, use your virtual environment's Python. The terminal uses a local test identity in its own process, so it can run while Supabase is unavailable. The running HTTP server still requires a valid Supabase session.

```sh
.venv/bin/python -m planner.cli
.venv/bin/python -m planner.cli "What does the Columbia Engineering CS BS catalog say about transfer credit?"
.venv/bin/python -m planner.cli --demo-plan
.venv/bin/python -m planner.cli --show-run RUN_ID
```

A planning query runs OpenAI intake before scheduling with the actual Columbia data. To keep the academic profile local, use `--plan-input /path/to/profile.json` with a structured `PlanInput` file. Public catalog and review calls use the public term, course and instructor identifiers. The demo flag supplies those fields directly and shows the local planning stages without a model call. Use `--offline` for keyword routing, `--json` for machine-readable results, and `--conversation UUID` to resume a prior terminal session. Type `/exit` to leave interactive mode.

The local file defaults to `.planner/planner.sqlite3`. Override it with `PLANNER_DB_PATH` or the CLI's `--db`. Each trace shows step nesting, timings, reasons for rejected schedules, sources used, scoring, and any reported model token usage. Traces store structured metadata and omit raw prompts and API keys. The SQLite conversation records do contain submitted messages.

Each new traced run also writes an indented JSON file to `traces/<run-id>.json`. The CLI prints its absolute path. Set `PLANNER_TRACE_DIR` to change the directory. To export an older run from SQLite, use `--show-run RUN_ID` with the original database. The default traces directory is ignored by Git.

### Live sources and connected services

- The runtime fetches Spring 2027 section tables and the SEAS CS BS core and foundation requirements from the Columbia Bulletin. The documented Open Data Service feed returned Columbia CAS login. The fallback uses published meeting times and observed enrollment, which is not a registration guarantee. It does not import unresolved prerequisites or individual meeting and section-link exceptions as verified facts. [Columbia Open Data Service](https://opendataservice.columbia.edu/doc) · [Computer Science Bulletin](https://bulletin.columbia.edu/columbia-engineering/academic-departments-programs/computer-science/)
- Teacher queries CULPA's current public course search, professor search, and course review endpoints for sections that survived validation. It requires exact course and instructor matches. Available stars are divided by five. Missing coverage, lookup limits and failures are reported. The old documented API host did not resolve. [CULPA](https://culpa.info/)
- For Google Calendar set `GOOGLE_CALENDAR_CLIENT_ID`, `GOOGLE_CALENDAR_CLIENT_SECRET`, and `GOOGLE_CALENDAR_REDIRECT_URI` (the absolute URL of `/v1/calendar/callback`). Use `GET /v1/calendar/connect` with the student session to obtain the consent URL. Add selected calendar IDs to `PlanInput.google_calendar_ids`; an empty list uses manual availability. Busy intervals fetched from Google remain in memory and are fetched again at plan approval. [FreeBusy API](https://developers.google.com/workspace/calendar/api/v3/reference/freebusy/query)
- For Gmail set the corresponding `GOOGLE_GMAIL_CLIENT_ID`, `GOOGLE_GMAIL_CLIENT_SECRET`, and `GOOGLE_GMAIL_REDIRECT_URI` (the absolute URL of `/v1/gmail/callback`). Both integrations use a server-side Fernet key in `PLANNER_TOKEN_ENCRYPTION_KEY`. Generate a local key with `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'` and keep the value out of version control. The email API exposes `POST /v1/email-drafts` and `POST /v1/email-drafts/{draft_id}/approve`. Approval requires the digest of the displayed immutable draft. A failed or ambiguous send is not retried automatically. [Gmail scopes](https://developers.google.com/workspace/gmail/api/auth/scopes)

## Design coverage audit

The filtering rule from the later design decision is implemented. Scheduling generates up to ten candidates, Validator rejects invalid candidates, Teacher adds context without dropping candidates, and Evaluation selects one.

| Area | Current implementation | Remaining spec work |
| --- | --- | --- |
| Preferences, eligibility and catalog | Live OpenAI intake, required field follow-ups, published core and area foundation rules, section schedule retrieval, conservative prerequisite checks, and preference ordering | Catalog year, tracks, transfer and waiver treatment, all degree categories, complete prerequisite and linked section coverage, and verified registration status. Public live coverage is Spring 2027 only. |
| Validation and calendar | Credits, linked IDs when available, open status, conflicts, earliest start and prerequisites. Google FreeBusy consent and queries are implemented. | Flexible busy blocks and exact validation code ordering. Real Google credentials and consent are required to verify the deployed integration. |
| Teacher and Evaluation | Exact course and instructor review lookup, rating and workload evidence, deterministic score breakdown, one recommendation and source links | Full program-credit coverage, richer workload extraction, per-course explanations and general minimal relaxation guidance. When components are missing, the result normalizes available weights. |
| Semester Assistant | Saved plan guidance and curated official policy, structured semester events, dates for weekly deadline queries, calendar-aware repairs, and OpenAI drafts with Gmail version confirmation | Nightly section checks, scheduled reminders and check-ins, feedback-driven preference changes, nearest office-hour slot suggestions, and connecting these structured actions through natural-language chat. |
| Harness and evaluation | Python orchestration, typed data, registered trace steps, narrow provider permissions, and SQLite persistence | Complete SDK handoff and separately registered tool contracts, independent baselines and comparative metrics, and production retention and deletion. |
