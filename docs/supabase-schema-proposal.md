# Supabase schema proposal

**Status** — For review. No Supabase project or database has been changed.

Keep the existing React and terminal API contract. React will use Supabase Auth for Google sign-in and send the resulting user access token to FastAPI. FastAPI will verify the session, derive the owner ID, and read or write to Postgres. The local test server and terminal can still use SQLite. Calendar and Gmail keep their separate consent flows.

## Student data

All student tables use UUID primary keys unless noted. Each carries an `owner_id` linked to `auth.users.id`. Use `timestamptz` for timestamps and `numeric` for credits. Keep user data in a schema that the Supabase Data API does not expose.

| Table | Main columns | Purpose |
| --- | --- | --- |
| `student_profiles` | `owner_id` (PK), `program_code`, `catalog_year` (optional), `class_year`, `target_graduation_term`, `min_credits`, `max_credits`, `earliest_start`, `interests`, `goals`, `preferred_course_codes`, `updated_at` | Current defaults. Planning limits must satisfy the same range checks as the API. Intake drafts remain separate so unfinished chat does not overwrite a confirmed profile. |
| `completed_courses` | `owner_id`, `course_code`, optional `term_code` and `source` | Student course history. Use `(owner_id, course_code)` as the primary key for the current contract. A catalog row for the requested term is not required for a historical course. |
| `conversations` | `id`, `owner_id`, `revision`, `intake_draft jsonb`, `created_at`, `updated_at` | Resumable chat and partial intake. The revision prevents concurrent turns from silently overwriting each other. |
| `chat_turns` | `id`, `owner_id`, `conversation_id`, `client_message_id`, `request_fingerprint`, `user_message`, `response jsonb`, `created_at` | One row per request and response. Unique `(owner_id, client_message_id)` enables retry without duplicating a message or a plan. The fingerprint detects a reused ID with different input. |
| `plans` | `id`, `owner_id`, optional `conversation_id`, `term_code`, `revision`, optional `selected_version_id` and `pending_version_id`, timestamps | The student's plan and its active and pending versions. Keep multiple plans for the same term, as the current app does. |
| `plan_versions` | `id`, `owner_id`, `plan_id`, `version_number`, `catalog_snapshot_id`, `input_snapshot jsonb`, optional `based_on_version_id`, `candidate_key`, `credits`, `score`, `score_components jsonb`, `scoring_version`, `evidence jsonb`, `created_at` | An immutable recommendation or repair. Evidence contains rationale, citations, coverage, and the review facts used to score that version. Preserve the profile and manual constraints used for reproducibility. Keep Google FreeBusy results in memory. |
| `plan_version_sections` | `owner_id`, `plan_version_id`, `catalog_snapshot_id`, `section_key`, `position` | Connects a version to its exact sections. The same public section can be used across many plans. |
| `plan_approvals` | `id`, `owner_id`, `plan_id`, `plan_version_id`, `expected_revision`, `idempotency_key`, `approved_at`, `receipt jsonb` | Approval history. One transaction verifies the revision, updates the selection, and records the receipt. Unique `(owner_id, plan_id, idempotency_key)` supports retries. |
| `semester_items` | `id`, `owner_id`, optional `plan_id`, `kind`, `title`, `details`, optional `starts_at` and `ends_at`, `idempotency_key`, `created_at` | Current office hours, deadline, feedback, and draft notes. Gmail delivery stays in the email tables below. No recurring reminder tables are needed for the current scope. |

## Catalog, traces, and providers

| Table | Main columns | Purpose |
| --- | --- | --- |
| `catalog_snapshots` | `id` (snapshot key), `term_code`, `program_code`, `source_kind`, `observed_at`, `content_hash`, `rule_groups jsonb`, `source_refs jsonb` | Shared immutable source versions from the Bulletin, Directory API, or approved backup. Student-specific repair overrides stay in the private plan version input. |
| `catalog_sections` | `snapshot_id`, `section_key`, `course_code`, `call_number`, `title`, `credits`, `availability`, `instructor`, `meetings jsonb`, `prerequisite_expression jsonb`, `linked_section_keys`, source URL | The exact section records the planner used. Primary key `(snapshot_id, section_key)`. Preserve unknown prerequisite or meeting data as unknown. |
| `trace_runs` | `id`, `owner_id`, optional `conversation_id`, `chat_turn_id`, `plan_id`, `operation`, `status`, `started_at`, `duration_ms` | Lists recent owner-scoped runs and supports the existing run ID URLs. Link to chat or plan records when available, including support for blocked runs. |
| `trace_steps` | `owner_id`, `run_id`, `step_no`, optional `parent_step_no`, `kind`, `name`, `status`, timings, `context_summary jsonb`, `details jsonb` | Powers the expandable UI. Parent steps must be from the same run. Keep the current redacted context format and omit raw prompts, credentials, full profile values, and private calendar events. |
| `email_drafts`, `email_delivery_attempts` | Draft ID, owner, exact recipients and content, approval digest. Attempt ID, owner, draft ID, approved digest, timestamps, state, optional Gmail message ID. | Separate an immutable draft from its send status. Claim a send once, record its outcome, and hold ambiguous outcomes for review. |
| `oauth_connections`, `oauth_states` | Owner, provider and scopes, encrypted credential or PKCE verifier, state hash for pending consent, expiry and timestamps | Backend-only Google secrets. Consume OAuth state once. Keep the encryption key separate from the database. |

Use relational keys and constraints for ownership, versions, and section membership. JSONB is for structured data whose shape varies, such as an unfinished intake, prerequisite expressions, API receipts, and different trace step payloads. Start with `(owner_id, created_at DESC)` or equivalent indexes for recent chat, plans, and traces, and `(snapshot_id, course_code)` for catalog lookups.

## Access and approval behavior

- Use a dedicated runtime Postgres role without table ownership or `BYPASSRLS`. Verify the Supabase token before opening an owner-scoped transaction, and set the owner in trusted, transaction-local context. Use owner policies on user tables and explicitly bind owner IDs in repository operations. Use the privileged connection for migrations and bootstrap.
- Use same-owner foreign keys for child records and same-plan foreign keys for selected and pending versions. This prevents one user's trace, approval, section link, or semester item from referencing another user's data. Keep OAuth credentials and privileged operations behind backend-only grants.
- Recheck hard constraints and fetch any needed FreeBusy data before committing a plan approval. Check the current revision again inside the write transaction. A repair adds a pending version. It becomes active only once explicitly approved.
- Freeze the source version used in a recommendation. Retain evidence sufficient to explain the result later. Deleting a user should remove their app records and credentials while preserving shared catalog snapshots. A cloud trace retention window should be an explicit product setting.

[Supabase row level security](https://supabase.com/docs/guides/database/postgres/row-level-security) · [Supabase Postgres connection options](https://supabase.com/docs/guides/database/connecting-to-postgres)

## Implementation sequence after review

1. Create a migration and verify constraints and owner isolation in a local or development Supabase database with two test identities. Test concurrent approval, repeated client message IDs, and read access to traces.
2. Add the Postgres repository behind FastAPI and keep the SQLite test path. Verify chat intake, plan creation, repair approval, and the React trace viewer against Postgres with the existing API shapes.
3. Wire authenticated React to Supabase Auth when the Google sign-in configuration is ready. Run a real test session and verify that the authenticated user can see only their own data.

**Suggested migration default** — Start with an empty cloud database. Keep existing local demo data and traces in SQLite. If there is local data worth keeping, transfer only explicitly selected records after matching each local owner to a verified Supabase user.

## Catalog migration ready for review

The catalog work is a separate migration from the student tables above. The [catalog SQL](../supabase/migrations/20261203032715_planner_catalog.sql) creates the private `planner_catalog` schema. Automatic approval review required explicit approval of this exact migration before creating anything in the connected Supabase project. The app currently keeps student state in SQLite.

| Catalog table | Main relationship and contents |
| --- | --- |
| `terms` | One row per Columbia Registrar term code |
| `imports` | A term has many imports. Each records the provider, observation time, content hash, expected count, and completion time. Readers use only completed imports. |
| `courses` | One stable source key per course. Stores its display code, title, and department. |
| `sections` | An import has many sections. Each references a course and records the call number, section code, credits, meeting slots, instructors, approvals, capacity, and enrollment observations. |
| `culpa_instructors` | One row per verified instructor ID from CULPA |
| `culpa_reviews` | A review references a CULPA instructor and carries the provider course ID, normalized Columbia course code, rating, workload classification, dates, and source URL. Review body text and reviewer information are not stored. |

Store normalized catalog facts and short evidence summaries when they serve an explanation. Keep the original Directory export local and ignored by Git. Do not copy transcript files, grades, student records, Google tokens, or prompts into the shared catalog. Department requirements and school policies still come from the Bulletin during planning. The catalog itself is a backend-only cache and has no access grants for browser roles.

The full backup was exercised locally against Postgres via PGlite. It produced **19,584 section rows** and **8,311 source course keys** covering Summer 2026, Fall 2026, Spring 2027, and Summer 2027. Public roles had no access to the catalog schema in that test. Column values such as observed seats may be stale and are not a registration guarantee.

### Fetch and refresh

- `GET /v1/catalog/courses?term=2027-spring&source=live&q=COMS%20W1004` calls the Directory API immediately. Use `source=backup` to read the provided export, `source=stored` for a completed Postgres import, or `source=auto` to try the live API, configured Postgres, then the local export. The response includes source, observation time, total matches and a bounded page.
- `GET /v1/catalog/reviews?course=COMS%20W1004&instructor=Christian%20Murphy` fetches exact course/instructor matches from CULPA.
- The corresponding `POST /v1/catalog/courses/refresh` and `POST /v1/catalog/reviews/refresh` routes persist a course import or matched review metadata. They require a valid app session, a server operator token (`X-Catalog-Refresh-Token` matching `PLANNER_CATALOG_REFRESH_TOKEN`), and a server-side `PLANNER_CATALOG_DATABASE_URL`. Use a restricted backend connection for runtime. The browser must never receive either secret.
- After the migration is approved and applied, the operator can import the entire local file with `.venv/bin/python -m planner.catalog`. This uses `PLANNER_CATALOG_DATABASE_URL` or the operator's `SUPABASE_CONNECTION`. Add `--term 2027-spring --live` to explicitly require the live JSON. Failed imports roll back and repeated copies of the same export do not create duplicate sections.
