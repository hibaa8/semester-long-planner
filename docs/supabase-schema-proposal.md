# Proposed Semester Planner database

**For review.** The [draft SQL](../supabase/migrations/20261203032715_planner_catalog.sql) defines six tables in the private `planner` schema. The migration has not been applied to Supabase. The existing application continues using SQLite for student data.

```mermaid
erDiagram
    AUTH_USERS ||--o| USERS : "supplies identity"
    USERS ||--o| PREFERENCES : "saves"
    USERS ||--o{ SCHEDULES : "owns"
    COURSES ||--o{ CLASSES : "offered as"
    SCHEDULES ||--o{ SCHEDULE_CLASSES : "includes"
    CLASSES ||--o{ SCHEDULE_CLASSES : "appears in"
```

| Table | Key and relationships | What it stores |
| --- | --- | --- |
| `users` | `id` is both the primary key and a reference to Supabase's existing `auth.users.id` | The app's student identity and when the app record was created. It can be empty until Google sign-in is wired. |
| `preferences` | `user_id` is both the primary key and a reference to `users.id` | One saved profile per student with school, major, year, target and graduation terms, max credits, interests, and confirmed course codes. |
| `courses` | `course_key` is the primary key | The catalog identity, code, title, and department. For example, COMS W3134. |
| `classes` | Primary key `(term_code, call_number)`. `course_key` references `courses`. | A specific offering of a course. It stores section code, meeting times, instructor display names, credits, enrollment, and where and when the data was observed. |
| `schedules` | `id` is the primary key. `user_id` references `users`. | A student's schedule for a term. It can be a draft, selected, or archived. Each student can have one selected schedule per term. |
| `schedule_classes` | Primary key `(schedule_id, call_number)`. Foreign keys link to both `schedules` and `classes`. | The classes included in a schedule. The keys enforce that the schedule and class belong to the same term. A small copy of the approved class details preserves what the student saved when the Directory changes. |

Supabase Auth owns Google sign-in. The app can create its `users` row on the first verified request with the same UUID, so there is no separate credential system. The database policies scope student rows to their owner. React can continue using the FastAPI API.

## Storage decisions

- **Course refreshes update Classes directly.** Each row carries a source and observation timestamp. The backend refreshes a whole term in one transaction and retains any class that drops from the current feed, so an existing schedule still points to a valid record. There is no imports table or copy of the raw export in the database.
- **Fetch CULPA as needed.** The Teacher Agent looks up the exact course and instructor when it needs evidence. There are no CULPA review or instructor tables. The class row still stores the instructor name Columbia published.
- **Save the selected timetable and planning inputs.** After approval of this migration, the app can store users, preferences, and schedules in Postgres. Keep transcript uploads, grades, raw review text, and provider credentials out of these six tables. Chat and traces can stay in the existing local storage for now.

## Existing data endpoints

- `GET /v1/catalog/courses?term=2027-spring&source=live&q=COMS%20W3134` requests the Registrar API immediately. Use `source=backup` for the JSON export, `source=stored` for Postgres, or `source=auto` to try those sources in that order.
- `GET /v1/catalog/reviews?course=COMS%20W3134&instructor=Paul%20Blaer` fetches matched CULPA evidence live.
- After the migration, `POST /v1/catalog/courses/refresh` updates a term. It requires app authentication, a server operator token and `PLANNER_CATALOG_DATABASE_URL`. The operator CLI `.venv/bin/python -m planner.catalog` can load all terms from the local export.

[Supabase Auth user data](https://supabase.com/docs/guides/auth/managing-user-data) · [Google sign-in](https://supabase.com/docs/guides/auth/social-sign-in/auth-google)
