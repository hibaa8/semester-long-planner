# Semester Planner system and evaluation

## Database schema and guardrails

The signed-in backend uses Supabase Postgres in the `course-assistant` project's private `planner` schema. Select **planner** in the [Supabase Table Editor](https://supabase.com/dashboard/project/xforbxaqhicjolgdgvxx/editor?schema=planner). The backend verifies the Supabase Auth bearer token before using the student's UUID. The local loopback demo and offline tests have separate SQLite stores and synthetic identities. Existing demo records stayed on disk. A hosted smoke test with the existing synthetic student verified that the normal planning endpoint wrote the draft, conversation and trace to Supabase (trace `ab591a23-c826-4a4a-9880-64703cd77eb5`).

| Table | Keys and relationships | Purpose |
|---|---|---|
| `planner.users` | UUID primary key references `auth.users.id` | Links a verified Supabase Auth user to the planner. |
| `planner.preferences` | `user_id` is both primary key and foreign key to `planner.users` | School, major, year, target and graduation terms, credit cap, interests and reviewed completed course codes. |
| `planner.courses` | Primary key `course_key` | Registrar course identifier, course code, title and department. |
| `planner.classes` | Primary key `(term_code, call_number)`. Foreign key `course_key` | Term-specific sections and observed enrollment, credits, instructors, meetings and source timestamp. |
| `planner.schedules` | Primary key `id`, foreign key `user_id`, unique `(id, user_id, term_code)` | Draft, selected and archived plans. A partial unique index allows one selected schedule per student and term. |
| `planner.schedule_classes` | Primary key `(schedule_id, call_number)`. Foreign keys `(schedule_id, user_id, term_code)` and `(term_code, call_number)` | Ordered selected sections and the section details used in the plan. The composite keys enforce a consistent student and term. |
| `planner.run_state` | Primary key `seq`, unique `(kind, owner, record_id)` | Server-only state for conversations, run traces, schedule snapshots and revisions, semester events, One Shot proposals and Google consent state. |

Enrollment observations are snapshots. CULPA is queried as needed. Run snapshots retain the limited evidence used to explain a recommendation. The app processes transcript uploads locally and stores the reviewed course codes on profile save. Original transcript files and grades stay out of the database. The normalized student and schedule tables use the verified Auth UUID. Browser clients reach these through FastAPI. The schema and operational table have RLS enabled and direct client access revoked. The [initial migration](../supabase/migrations/20261203032715_planner_catalog.sql) and [run-state migration](../supabase/migrations/20261203085438_planner_run_state.sql) are the executable definitions.

### How the schema protects student data

| Boundary | Enforced by | What it means in practice |
|---|---|---|
| Browser access to `planner` | Supabase schema and table grants | The `anon` and `authenticated` roles cannot access the schema directly. Students call the FastAPI backend with their Supabase session. |
| Profile and schedule ownership | Verified Supabase Auth UUID and owner-scoped backend queries | The API uses the signed-in student's UUID to select and update student records. A guessed plan, conversation or trace ID from a different account returns `404`. |
| Schedule and section integrity | Composite foreign keys in Postgres | A schedule entry must match its parent schedule's student and term and reference a real catalog section in that term. |
| One selected schedule per term | Partial unique index in Postgres | A student can keep drafts and archived plans while selecting one schedule for a term. |
| Internal records such as chats and traces | Private `planner.run_state` and server-side owner keys | The backend includes the verified owner on lookups. Postgres enforces uniqueness for each `(kind, owner, record_id)` tuple. |
| Hand-picked schedules | Private `planner.run_state` keyed by student and term | Each add or remove saves a new draft revision. Review runs the full schedule validator. Selection saves the result through the same approval path as a generated schedule. |

All seven tables have row-level security enabled. The four normalized student tables also have `auth.uid()` ownership policies. The backend connects with a server role, so its verified-owner checks control which student records an API request can access. The catalog and run-state tables are available through the server's narrowly scoped queries.

## Agents, skills and tools

| Agent or stage | Implemented skills | Tools and data | Output |
|---|---|---|---|
| Triage | Classify new planning, existing-schedule changes, academic research, and saved-plan help | Structured OpenAI classification or deterministic routing. Reads conversation state and the policy index. | Typed route and explicit preferences. |
| Preferences | Collect missing fields and order potentially relevant sections | Profile and reviewed course history, current term snapshot, Columbia Bulletin requirement groups | Ordered course groups and a validated planning request. |
| Scheduling | Generate up to ten section combinations within the search budget | Postgres snapshot through the Directory adapter, published section and prerequisite data, manual availability or authorized Google FreeBusy | Candidate schedules with section IDs. |
| Validator | Check offered status, credits, prerequisites, repeats, linked sections, meeting and calendar conflicts and explicit course-count or start-time constraints | Deterministic Python checks against canonical section records and student constraints | Valid candidates and machine-readable rejection codes. |
| Teacher | Match reviews against both course code and instructor and attach evidence to valid candidates | CULPA course search, professor search and filtered review API. Departmental/catalog instructor names appear even when coverage is sparse. | Per-section instructor context and coverage. |
| Evaluation | Rank the validated schedules and explain tradeoffs | Degree-progress, course-load, preference, professor and workload rubric. Revisions favor retaining courses and sections. | Recommendation, ranked alternatives and explanations. |
| Academic Research Agent | Answer catalog, policy, course, and instructor questions | Term catalog, school- and term-scoped Columbia policy index, matched CULPA reviews, and restricted public Columbia web search | Cited academic answer or an explicit evidence gap. |
| Course Assistant | Answer questions about the selected plan and saved semester items; prepare action previews | Selected plan and semester events, approval-gated Gmail and Calendar | Grounded saved-plan guidance or a previewable action. |
| One Shot | Propose one schedule in a single model response | Same term snapshot and constraints with a bounded catalog payload. Uses the shared Validator after generation. | Proposed section IDs, rationale and any validation failures. |
| Blind Schedule Judge | Score anonymous A/B schedules on the same rubric | Shared Bulletin evidence, course history, availability and course/instructor-matched CULPA. Includes applicable labeled community anecdotes. | Scores and reasons per criterion, validation status and winner. |

To use instructor preferences, include them in the planning request. For example, “Plan my schedule. I prefer Professor Adam Cannon and discussion-based classes.” Named preferences are checked against the published section instructor. Teaching-style preferences use text from reviews matched to the same course and professor. The result explains which preferences had supporting evidence. Chat preferences are recorded with the plan inputs.

The evaluator prioritizes the published year-by-year sequence and specific requirements, then favors courses in the major, including when the student has already filled the corresponding elective slots. A specifically requested course or professor can bring a cross-department elective forward. Broad interests such as AI help rank options within those priorities. The scheduler reserves part of its search for major-heavy schedules and uses the full catalog for feasible fallbacks. Courses are assigned to distinct requirement slots except where a published rule permits overlap. For example, Engineering Computer Science can use MATH UN2015 for both linear algebra and probability. The explanation identifies courses that satisfy a requirement, courses that prepare the student for a stated interest, and electives whose requirement credit could not be verified.

The Bulletin supplies degree rules and course descriptions. The Directory supplies term sections, meeting times, instructors, and published enrollment status. The planner excludes full, closed, and unverified sections. It rechecks the term catalog when revising or selecting a schedule. When the live Directory is unavailable, it labels the stored export or Bulletin observation it used. A stored open flag cannot reopen a section the current Bulletin shows as closed.

The planner checks the full Directory export for the target term. It matches sections against the major's current Bulletin pages and an index of course titles, subject keywords, published coursework and prerequisites from Columbia College and Columbia Engineering. Sections with uncertain prerequisites, permission, or meeting times stay outside automatic recommendations. Refresh the index with `.venv/bin/python -m evaluations.build_bulletin_index planner/resources/columbia-bulletin-index.json`. Verify current seats in Vergil.

Verified major and school requirements take priority. The search tries fitting interest-aligned electives alongside degree courses, then looks across the eligible catalog for other combinations. Columbia College Global Core and science recommendations use the published lists. [Global Core](https://bulletin.columbia.edu/columbia-college/core-curriculum/global-core-requirement/) · [Science requirement](https://bulletin.columbia.edu/columbia-college/core-curriculum/science-requirement/)

In a follow-up, ask for another option, a different course count, a subject, a professor, a teaching style, or a time constraint. Triage starts from the current plan’s inputs. The Validator rechecks the saved candidates, then the evaluator favors schedules that match the new request while preserving current sections. If none match, the scheduling workflow searches again. The result is a proposal you can review and select.

Preferences guide the scheduler before its bounded search, so relevant courses have a chance to appear among the candidates. After validation, the Teacher Agent attaches evidence from the exact course and instructor. The final evaluator scores subject preferences and instructor fit separately and explains the tradeoffs.

**Preferred workload** contributes up to 15% when specified. Light targets at most 25% heavy courses, Balanced at most 50%, and Challenging at least 50%. These are planner scoring settings. Matched reviews can establish whether the schedule meets a workload preference. When the review range is inconclusive, the planner estimates fit using course levels for unrated sections and identifies those courses in the rationale. The evidence also shows assignments explicitly described in the Bulletin, such as weekly problem sets or group projects. [Columbia course numbering](https://bulletin.columbia.edu/general-studies/courses/key-to-course-listings/)

In a live evidence check on four Spring 2027 sections, 14 CULPA reviews matched the course and listed instructor. Workload evidence covered two courses, yielding an estimated heavy-course share of 25–75%. The sample received no workload-fit score for either Light or Balanced. This is a four-section evidence check. [Advanced Programming course site](https://www.cs.columbia.edu/~jae/3157/) · [UI Design course site](https://coms4170.cs.columbia.edu/2025-spring/) · [Advanced Programming forum discussion](https://www.reddit.com/r/columbia/comments/gos4p9/) · [UI Design forum discussion](https://www.reddit.com/r/columbia/comments/162zpcq/)

These are Python skills and service adapters. They have no OpenAI SDK function-tool registrations, SDK lifecycle hooks or SDK handoffs. The app controls the calls and validates typed model outputs before using them.

## Policies and hooks

Policy questions about add/drop and withdrawal, grading options, Core overlap, Core petitions, and cross-registration use a reviewed public-policy index. The retriever filters by topic, school, course situation, and term, and assembles the answer from approved policy summaries. The chat carries the scope into short follow-ups. The index has 2026–27 policy and selected calendar coverage, with source links and explicit gaps for unsupported terms or cases. [Policy index](../planner/policy_retrieval.py)

The policy evaluation checks 24 scenarios through the chat API, including answers with the right citation, incomplete or unsupported scope, and follow-up questions. The previous release passed 1/24 with its model disabled. The policy index passed 24/24 under the same conditions. This test measures deterministic policy coverage. The previous release’s online search can give additional answers when enabled. To run the comparison fixtures locally, use `.venv/bin/python -m evaluations.policies`. See the [schedule benchmark](student-fit-audit.md) for separate schedule-quality scores.

- **Registrar and catalog.** Plans use verified term dates, section IDs, instructor records and published prerequisites. Unresolved prerequisites, linked requirements and instructor permission for covered Columbia College seminars are handled conservatively. The Directory API may redirect to a campus login. The backend can use the hosted catalog snapshot when that occurs.
- **Engineering.** Computer Science includes the core, area foundations, CS electives and general technical electives. Earth and Environmental Engineering includes named courses and selected choices from the program sequence. Lab combinations and adviser-approved electives need individual verification. [Computer Science BS](https://bulletin.columbia.edu/columbia-engineering/academic-departments-programs/computer-science/undergraduate-programs/computer-science-bs/) · [Earth and Environmental Engineering BS](https://bulletin.columbia.edu/columbia-engineering/academic-departments-programs/earth-environmental-engineering/undergraduate-programs/earth-environmental-engineering-bs/)
- **Columbia College and General Studies.** Computer Science uses the BA rules, including three area foundation courses and three CS electives. Psychology and Political Science use their own introductory, methods, distribution or elective, and seminar rules where verified. General Studies uses its own enrollment policy and Core coverage includes University Writing, Art Humanities, and Music Humanities. Transfer credits, remaining Core areas, declared Political Science subfields, and cohort exceptions still require an advisor’s degree audit. [Columbia College Bulletin](https://bulletin.columbia.edu/columbia-college/) · [General Studies majors](https://bulletin.columbia.edu/general-studies/majors-concentrations/) · [General Studies Core](https://bulletin.columbia.edu/general-studies/the-core/)
- **Trace middleware.** On traced POSTs, creates a run ID, binds it to the authenticated user, and saves a JSON report. Spans capture agent summaries, provider outcomes, rejection codes, scores and model usage. Local trace files are written under `traces/` when configured. Provider secrets, raw transcripts and calendar event content stay out of traces.
- **Write and approval hooks.** Plan selection revalidates before storing the selection. A revision first checks earlier candidates, then regenerates when needed. Gmail and Calendar writes require separate OAuth grants and approval of the exact preview. Calendar exports use deterministic IDs so retries can recognize events already created.

## Student privacy and source access

- **One student per session.** The API derives the owner from the verified Supabase access token. It ignores caller-supplied owner headers. Conversations, plans, traces, email drafts and semester items are fetched with that owner key. Guessed IDs from another account return `404` without confirming whether a record exists. The private `planner` schema has no client grants.
- **Refusal before retrieval.** Chat and email drafting check for explicit requests to obtain another student's information, impersonate someone, expose credentials, or retrieve restricted material. These requests receive `403` before the app reads planner context or calls OpenAI. The denial log contains a reason code. The check is a user-facing refusal layer. A request that evades wording detection still runs with the same owner-scoped data and limited tool capabilities.
- **Fixed public sources.** Public evidence requests are restricted to the implemented Columbia Bulletin paths, the Columbia Psychology department’s published Special Elective list, the public Course Directory endpoint, and CULPA course, professor and review operations. Provider calls use HTTPS, omit session credentials and stop at redirects. A manual review lookup must match an instructor and course in the selected term’s published catalog. The planner does not visit URLs supplied in chat, sign in to campus portals, or try to bypass a login or paywall. If the public Directory redirects to Columbia login, the planner uses its stored catalog snapshot when one is available.
- **Google permissions.** Calendar availability is limited to FreeBusy from the primary calendar of the account the student connected. Calendar writes and Gmail sends require separate consent and approval. A pasted calendar ID cannot be used to look up a classmate's availability.
- **Student-supplied files.** The transcript upload reads the submitted file locally and returns course rows for review. It cannot establish the ownership of a file from its contents.

See [guardrails.py](../planner/guardrails.py) for the request checks and public-source boundary, and [test_guardrails.py](../tests/test_guardrails.py) for the regression checks.

## Example from the authenticated Spring 2027 run

Trace `f1765763-b911-49d2-a2b4-355869880309` came from a synthetic sophomore in SEAS Computer Science. The profile had completed introductory programming, data structures, Engineering computing and Calculus I–II. The student wanted AI and machine learning and capped the schedule at 18 credits.

| Stage | Recorded activity |
|---|---|
| Triage and Preferences Intake | Read the verified user's profile and routed “Plan my schedule” to planning. |
| Preferences | Read six Columbia Bulletin pages successfully, combined 15 requirement groups with student history, and ranked 79 course groups. The Directory API redirected, so the app read the hosted Spring 2027 snapshot. |
| Scheduling | Used 27 eligible section records to build ten schedules. No availability blocks were supplied in this example. |
| Validator | Accepted six. Rejected four for overlapping sections. |
| Teacher | Looked up ten section records in CULPA and matched ten reviews across three sections. Retained all six valid candidates for evaluation. |
| Evaluation and persistence | Selected the 17-credit candidate below. Its weighted planner score was 6.95/10, compared with 6.63 for the runner-up. Supabase stored the plan under the synthetic student. |

| Chosen course | Instructor | Why it was selected |
|---|---|---|
| COMS W3157 Advanced Programming | Brian Borowski | CS core after Data Structures. Four matching CULPA reviews. |
| COMS W3203 Discrete Mathematics | Adam H. Cannon | CS core. |
| MATH UN2015 Linear Algebra and Probability | Tommaso M. Botta | Can satisfy both the linear algebra and probability/statistics requirements, with credits counted once. |
| COMS W4170 User Interface Design | Lydia Chilton | Upper-level CS coursework. Four matching CULPA reviews. |
| STAT GU4001 Introduction to Probability and Statistics | Banu Baydil | Additional quantitative coursework within the 18-credit cap. Two matching CULPA reviews. |

The recommendation earned 94% on degree progress, 100% on course load, and 65% on the instructor component. The run recorded 0% on direct interest matching and insufficient evidence to score the workload component. The recommendation therefore advanced core coursework while leaving the stated AI interest unfulfilled in this term. The rubric normalizes available weighted components.

## Implementation map

- Agent routing and saved-plan guidance are in [chat.py](../planner/chat.py). Academic fact lookup is in [assistant_research.py](../planner/assistant_research.py). Candidate construction, validation, professor enrichment and ranking are in [workflow.py](../planner/workflow.py).
- [sources.py](../planner/sources.py) and [programs.py](../planner/programs.py) resolve term and program evidence. [directory.py](../planner/directory.py) normalizes section observations. [comparison.py](../planner/comparison.py) runs One Shot and the blind judge.
- [api.py](../planner/api.py) applies identity and approval checks. [storage.py](../planner/storage.py) and [catalog.py](../planner/catalog.py) handle operational and relational persistence. [tracing.py](../planner/tracing.py) records the run summaries.
- Supabase's advisor reports the intentional absence of browser RLS policies on the private catalog and run-state tables. It separately reports that the project's leaked-password protection is disabled. [Supabase password security](https://supabase.com/docs/guides/auth/password-security#password-strength-and-leaked-password-protection)

See the [degree and preference rerun](columbia-evaluation-degree-fit.md) for the current scores and the [original 20-case evaluation](columbia-evaluation.md) for the earlier side-by-side schedules and methodology.
