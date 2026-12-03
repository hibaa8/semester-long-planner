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

- The runtime attempts the Spring 2027 Course Directory JSON feed first. When that endpoint redirects to Columbia CAS or returns no usable data, the planner reads the term-matched export at `.planner/course-directory-backup.json` or the path in `PLANNER_DIRECTORY_BACKUP`. With neither source available, it uses public Bulletin sections. The export remains local and is excluded from Git. Directory records match catalog course rules and section call numbers, with stale availability labeled. Unverified prerequisites and part-term sections are excluded. [Columbia Open Data Service](https://opendataservice.columbia.edu/doc) · [Computer Science Bulletin](https://bulletin.columbia.edu/columbia-engineering/academic-departments-programs/computer-science/)
- The program imports the published ENGI E1006 prerequisite, mathematics, CS core, and area foundations. It applies the published level and credit thresholds for both elective categories within the catalog coverage available to the planner. MATH UN2015 can satisfy both applicable math requirements with credits applied once. Advisor decisions, grades, and program restrictions that require transcript details remain guidance.
- `GET /v1/registration/2027-spring` serves the published advance registration window (November 16–25, 2026) and Change of Program deadline (January 29, 2027). Chat can answer registration questions from the same sourced facts. Check Vergil for your personal appointment and school-specific rules. [Academic Calendar](https://registrar.columbia.edu/content/academic-calendar) · [Registration for Students](https://registrar.columbia.edu/content/class-registration-students)
- Teacher queries CULPA's current public course search, professor search, and course review endpoints for sections that survived validation. It requires exact course and instructor matches. Available stars are divided by five. Missing coverage, lookup limits and failures are reported. The old documented API host did not resolve. [CULPA](https://culpa.info/)
- For Google Calendar set `GOOGLE_CALENDAR_CLIENT_ID`, `GOOGLE_CALENDAR_CLIENT_SECRET`, and `GOOGLE_CALENDAR_REDIRECT_URI` (the absolute URL of `/v1/calendar/callback`). Use `GET /v1/calendar/connect` with the student session to obtain the consent URL. Add selected calendar IDs to `PlanInput.google_calendar_ids`; an empty list uses manual availability. Busy intervals fetched from Google remain in memory and are fetched again at plan approval. [FreeBusy API](https://developers.google.com/workspace/calendar/api/v3/reference/freebusy/query)
- For Gmail set the corresponding `GOOGLE_GMAIL_CLIENT_ID`, `GOOGLE_GMAIL_CLIENT_SECRET`, and `GOOGLE_GMAIL_REDIRECT_URI` (the absolute URL of `/v1/gmail/callback`). Both integrations use a server-side Fernet key in `PLANNER_TOKEN_ENCRYPTION_KEY`. Generate a local key with `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'` and keep the value out of version control. The email API exposes `POST /v1/email-drafts` and `POST /v1/email-drafts/{draft_id}/approve`. Approval requires the digest of the displayed immutable draft. A failed or ambiguous send is not retried automatically. [Gmail scopes](https://developers.google.com/workspace/gmail/api/auth/scopes)

## Design coverage audit

The filtering rule from the later design decision is implemented. Scheduling generates up to ten candidates, Validator rejects invalid candidates, Teacher adds context without dropping candidates, and Evaluation selects one.

| Area | Current implementation | Remaining spec work |
| --- | --- | --- |
| Preferences, eligibility and catalog | Live OpenAI intake, required field follow-ups, published prerequisite, math, core and foundation rules, catalog-backed elective classification, section schedule retrieval, conservative prerequisite checks, and preference ordering | Catalog year, tracks, full school degree audit, transfer and waiver treatment, complete prerequisite and linked section coverage, and personalized registration appointments. Public live coverage is Spring 2027 only. |
| Validation and calendar | Credits, linked IDs when available, open status, conflicts, earliest start and prerequisites. Google FreeBusy consent and queries are implemented. | Flexible busy blocks and exact validation code ordering. Real Google credentials and consent are required to verify the deployed integration. |
| Teacher and Evaluation | Exact course and instructor review lookup, rating and workload evidence, deterministic score breakdown, one recommendation and source links | Full program-credit coverage, richer workload extraction, per-course explanations and general minimal relaxation guidance. When components are missing, the result normalizes available weights. |
| Semester Assistant | Saved plan guidance and curated official policy, structured semester events, dates for weekly deadline queries, calendar-aware repairs, and OpenAI drafts with Gmail version confirmation | Nightly section checks, scheduled reminders and check-ins, feedback-driven preference changes, nearest office-hour slot suggestions, and connecting these structured actions through natural-language chat. |
| Harness and evaluation | Python orchestration, typed data, registered trace steps, narrow provider permissions, Supabase-backed signed-in persistence, and a blind model benchmark | Production retention and deletion, and broader externally labeled evaluations. |

## Routing and agent inventory

![Planner workflow showing Triage routes, schedule validation, instructor evidence, and final selection](docs/planner-workflow.svg)

Triage routes a request for a new schedule to Preferences. A request about managing, reviewing, or repairing courses the student has already chosen goes to the Semester Agent. The router receives a flag for whether the student has selected a schedule in the app. If the student selected courses elsewhere, they can still ask for semester help, but they need to identify those courses. Creating a plan or requesting a repair never changes the selected schedule. A structured repair proposal runs the same planning pipeline and requires separate approval.

| Role | Current skills and tools | Output |
| --- | --- | --- |
| Triage | OpenAI structured intent and extraction via the Agents SDK, or offline keyword routing. Server-provided context contains an indication of a selected plan and an index of curated policy sources. | Intent, explicitly provided preferences, or policy source IDs |
| Preferences | Collect required inputs, ask for missing fields, and prioritize eligible coursework against the profile, the catalog rule groups, and the sophomore sequence when applicable. | Typed plan input or follow-up, then ordered course groups |
| Scheduling | Filter eligible offerings from the selected term snapshot, build bounded section combinations, and favor the saved schedule during a repair. The backend supplies any separately authorized Google Calendar FreeBusy intervals. | Up to ten candidate schedules |
| Validator | Check hard constraints including prerequisites, credit range, linked components, meeting conflicts, manual or authorized busy blocks, section status, and earliest start. Recheck a candidate at approval. | Accepted candidates and rejection codes |
| Teacher | Fetch CULPA course, professor, and review records on the live path, match course and instructor, and attach evidence to each survivor. | Review evidence keyed by candidate and section |
| Evaluation | Apply the score rubric for degree progress, preferences, instructor fit and workload when available. For a repair, prioritize fewer changes to the selected schedule before comparing scores. | One recommendation with score components and source references |
| Semester | Read the conversation’s recommendation or the selected schedule and saved items, explain course load, list deadlines and office hours, and cite verified policy. Separate structured backend routes save events, request repairs, draft with OpenAI, and send via Gmail after exact approval. | Grounded guidance, a saved item, a proposed repair, or a draft |

The backend orchestrates handoffs through Python calls. Trace middleware starts and finishes each request trace, and spans capture stage and tool timing, rejection codes, evidence IDs, scores, and model token usage when available. These traces are application instrumentation. The roles currently have no SDK lifecycle hooks, registered SDK function tools, or SDK handoffs. The OpenAI intake and draft calls receive instructions and a typed output schema. Database writes, approved plan changes, and email sends stay under server control.

## React test workspace

From the repository root, install and build the frontend, then start the loopback test server.

```sh
npm --prefix frontend ci
npm --prefix frontend run build
.venv/bin/python -m planner.webdev
```

Open [localhost:8000](http://127.0.0.1:8000). Fill out the profile or click **Load example**, select **Save Profile**, then ask **Plan my schedule** in chat. The profile endpoint stores the fields separately from generated plans. Ask follow-up questions in the same chat as soon as a schedule is generated. Select the recommendation to make it the saved schedule for future chats. Use **View trace** under a response and expand a stage to inspect its recorded context and outputs. Recent runs persist after a refresh, and the JSON remains available under `traces/`.

The local workspace uses demo data and offline chat routing by default. Start with `--live-catalog` for public Columbia and CULPA data, and add `--openai-chat` when you want submitted chat messages routed through OpenAI. The local server binds to loopback and uses a separate SQLite file, `.planner/web-test.sqlite3`. It does not require Supabase or enable Google connections. The main FastAPI server still requires normal authentication.

The frontend reads `X-Planner-Run-ID` from each response and fetches `GET /v1/traces/{run_id}` for that signed-in user. `GET /v1/traces` returns the latest 25 runs for the same user. Trace context includes fields present, term and snapshot IDs, candidate IDs, and recorded checks. Raw prompts, profile values such as completed courses, credentials, and calendar events are not included. Earlier local trace files are still accessible through the terminal.


Upload one PDF or image (up to 12 MB) under **Upload Transcript**. Selectable PDF text is extracted locally when the file opens without a password and allows text extraction. Scans and photos use Apple Vision on macOS (with Swift installed) or Tesseract on other hosts, with Poppler for scanned PDFs. You can cancel from the form. The local OCR deadline is 22 seconds for images and 35 seconds for PDFs. The review list lets the student correct codes and confirm which courses are completed before saving. Transcript files, raw OCR output, and grades are not stored or sent to OpenAI. The saved profile includes reviewed course codes. School and major accept names such as SEAS and Computer Science, while the planner supports Spring 2027 SEAS CS, Columbia College Psychology and Columbia College Political Science. The form applies a 12-credit minimum for a full-time plan.


## Compare a schedule with One Shot

After the planner returns a schedule, click **One Shot** in the sidebar to request a single structured model response. It gets the same term snapshot, published requirements, preferences, and availability. The response shows any deterministic validation failures. The baseline is generated on demand and saved with the plan and candidate.

Click **Evaluate** to send two anonymized schedules in randomized order to the separate Blind Schedule Judge. The judge receives both sets of sections, the original student constraints, matching CULPA evidence, Columbia degree rules, and applicable, explicitly anecdotal community evidence. It never receives either generator’s reasoning or identity. The UI shows both schedules, 1–10 scores and reasons per criterion, and the evidence used. Calendar fit is 30%, workload 25%, degree progression 25%, and preferences 20%. No known calendar data is marked unverified. A failed hard constraint prevents that schedule from winning. One judge run is a single comparison; use multiple profiles and busy-block scenarios to evaluate the system across students.

**One Shot** and **Evaluate** require OpenAI even when chat uses deterministic routing. Set `PLANNER_EVALUATION_MODEL` to choose a model for both or use the configured default. Both actions record their own traces.

## Store and use a schedule

Set `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` for access token verification, and `PLANNER_CATALOG_DATABASE_URL` to a TLS-verified Postgres connection for the backend. On IPv4 hosts, use the Supabase session pooler connection string. Set `PLANNER_CATALOG_SSLROOTCERT` to the root certificate downloaded from the project’s Database Settings when its CA is absent from the system bundle. The authenticated service stores preferences, draft recommendations, and selected schedules in the private `planner` schema. The student row is created from the verified Supabase UUID. Any prior selection for that term is archived when a new selection is approved. The signed-in backend stores chats, trace copies, frozen planning evidence, One Shot proposals, and other operational state in the private `planner.run_state` table. The loopback demo and offline tests use separate SQLite files.

To test the Semester Agent, ask “What classes do I have on Tuesday?”, “Who teaches my courses?”, “What is the workload for my schedule?”, or “Draft an email to my Advanced Programming professor asking about office hours.” Course and policy answers include source references when available.

Selecting a verified schedule enables the calendar preview. For writes, configure `GOOGLE_CALENDAR_WRITE_CLIENT_ID`, `GOOGLE_CALENDAR_WRITE_CLIENT_SECRET`, `GOOGLE_CALENDAR_WRITE_REDIRECT_URI` pointing to `/v1/calendar/write/callback`, and `PLANNER_TOKEN_ENCRYPTION_KEY`. Calendar write consent is separate from Google sign-in and from Calendar FreeBusy. The backend only writes meetings from the approved preview to the primary calendar. Retry the same approval if some events fail. Stable event IDs prevent duplicate additions. For email sending, use the existing Gmail consent and exact-draft approval endpoints. A chat draft itself performs no send.

## Course load, alternatives, and revisions

The planner scores Columbia Engineering schedules against an eight-term planning average of 16 credits and a goal of about five academic courses. It respects the saved maximum and the standard engineering limit of 21 credits. Columbia College guidance is separate and cites an average of 15.5 credits, typically four to five courses, and a standard 18-credit ceiling. The live planner covers SEAS Computer Science and Columbia College Psychology and Political Science, with partial degree-audit coverage. Credit targets are planning guidance. Listed course credit, prerequisites, timing, and instructor evidence come from the term snapshot and matched review records.

The recommendation shows the planner's weighted rubric and professor evidence. Use the alternatives menu to compare valid schedules, or expand the rejected candidates to see their validation failures. The Blind Judge's **Evaluate** button scores the separate Planner versus One Shot comparison.

Send “I want five classes,” “I want more classes,” “I prefer four courses,” or “No classes before 10 AM” in the same chat. The Validator first checks existing schedules against the updated count or start-time preference. The Evaluation Agent prefers keeping courses and sections from the previous recommendation, then uses the rubric. If no existing candidate passes, the planner searches again and preserves the saved constraints. Selecting the new recommendation is a separate step. New trace files have an `agent_summaries` section alongside the underlying steps.
