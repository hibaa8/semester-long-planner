# Vercel Hobby deployment

The student planner runs as one FastAPI app with the compiled React UI on the same origin. Vercel builds the frontend through `pyproject.toml` and uses `app.py` as the FastAPI entry point. The function allows up to 120 seconds, within Hobby's 300-second limit with Fluid Compute enabled. Use a personal, non-commercial Hobby project. OpenAI usage is billed separately by OpenAI. [FastAPI on Vercel](https://vercel.com/docs/frameworks/backend/fastapi) · [Vercel Hobby](https://vercel.com/docs/plans/hobby) · [Function duration](https://vercel.com/docs/functions/configuring-functions/duration)

## Import and configure the project

1. Import the GitHub repository in your Vercel account. Use the repository root and the FastAPI framework preset. Keep Fluid Compute enabled. The repository defines the build command. Leave Vercel's output directory unset.
2. Set the variables below for Production. For a preview deployment, supply the corresponding preview database and auth settings. Keep server credentials in Vercel environment variables.
3. Use a Supabase database with the planner schema and a seeded Spring 2027 course catalog. For an existing planner database, apply `20261203202036_add_coursework_preferences.sql` before deploying the app. For a new database, apply all SQL migrations under `supabase/migrations/` in version order. The catalog importer can load a saved Course Directory export if the live endpoint redirects to Columbia sign-in. See [database schema and catalog behavior](planner-system.md).
4. Vercel defaults to guest mode. Each browser gets a private guest session for the planner, and the server stores that session’s data separately from signed-in student records. Guest chat uses local routing with the live catalog. Google integrations and model-backed comparisons require signed-in mode.

To enable signed-in accounts later, set `PLANNER_HOSTED_SIGN_IN=1` and enable the Google provider in Supabase Auth. Allow the exact deployed app URL with a trailing slash, and register the Supabase callback URL in your Google OAuth client. Google Calendar and Gmail each use their own consent flow. [Google OAuth setup](https://supabase.com/docs/guides/auth/social-sign-in/auth-google) · [Supabase redirect URLs](https://supabase.com/docs/guides/auth/redirect-urls)

| Environment variable | Value |
|---|---|
| `SUPABASE_URL` | HTTPS Supabase project URL for signed-in mode |
| `SUPABASE_PUBLISHABLE_KEY` | Supabase publishable key or legacy `anon` key for signed-in mode |
| `PLANNER_CATALOG_DATABASE_URL` | Supabase Postgres connection URI. The transaction pooler provides IPv4 access for short-lived serverless connections. |
| `OPENAI_API_KEY` | Server-side key for model-backed chat, One Shot and Evaluate in signed-in mode |

The browser receives only the Supabase URL and publishable key. The backend verifies each bearer token and scopes database access to that student. The database connection uses TLS verification. [Supabase connection pooling](https://supabase.com/docs/guides/database/connecting-to-postgres/pooling-and-limits)

## Connect Google Calendar and Gmail

1. Enable the Calendar and Gmail APIs in the Google Cloud project that owns the OAuth web client. Add the app's exact `https://<host>/v1/calendar/callback` URL to that client's authorized redirect URIs. If Google Auth Platform is in Testing mode, add each person who will connect as a test user. [Calendar API setup](https://developers.google.com/workspace/calendar/api/quickstart/python) · [Gmail API setup](https://developers.google.com/workspace/gmail/api/auth/web-server)
2. In Vercel Production, set `GOOGLE_CALENDAR_CLIENT_ID`, `GOOGLE_CALENDAR_CLIENT_SECRET`, and `GOOGLE_CALENDAR_REDIRECT_URI` from that web client. The planner requests separate consent for availability, export, and send-only Gmail using the shared client and callback. Existing `GOOGLE_CALENDAR_WRITE_*` and `GOOGLE_GMAIL_*` settings can supply complete separate client configurations.
3. Calendar export requests the owned-event and free/busy scopes. If a student granted export before both scopes were requested, reconnect Calendar export or connect Calendar availability. Review the separate statuses in Connected accounts.
4. Set `PLANNER_TOKEN_ENCRYPTION_KEY` to a Fernet key generated with `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'`. Keep it stable across redeployments. Changing it means users must reconnect. Redeploy and check `google_services` in `/health`.
5. In **Connected accounts**, connect the Google permissions you need. For Calendar export, select a verified schedule, preview the class meetings, and approve. For email, review the recipients and draft before approving the send.

Calendar preview compares the schedule’s meeting IDs against Google Calendar. Export skips meetings already present and meetings Google marks as cancelled. It sends up to 12 approved missing meetings per request, and it reports the remaining meetings if Google throttles the export.

Gmail consent and a successful token refresh can both work while the Gmail API is disabled in the OAuth client's Cloud project. A send rejected with Google’s `SERVICE_DISABLED` or `accessNotConfigured` reason leaves the reviewed draft available to retry after the project administrator enables `gmail.googleapis.com`. For ambiguous provider failures, check Sent before retrying.

## Check the deployment

After deployment, open `/health` and check that it reports `live_catalog: true`. The app URL should open directly to the planner in guest mode. Save a profile, ask for a plan, and refresh to confirm the saved profile remains available. A separate browser session should start with a blank profile.

The hosted app persists traces in Supabase. Local trace files are available through the localhost runner. The hosted transcript control accepts PDFs with selectable text up to 4 MB. PNG, JPEG, and WebP images up to 12 MB are read in the browser using OCR assets served with the app. Only recognized course rows are submitted for parsing, and the student reviews them before saving. The localhost runner can also read scanned PDFs when native OCR is installed.


## Run the release evaluations

Build the frontend before starting the isolated localhost test server. Use a new scratch directory so the evaluation cannot overwrite a local student profile.

```sh
scratch="$(mktemp -d)"
.venv/bin/python -m evaluations.release_fixture > "$scratch/snapshot.json"
PLANNER_ENV_FILE=/dev/null PLANNER_SNAPSHOT_FILE="$scratch/snapshot.json" \
  .venv/bin/python -m planner.webdev --port 8765 --db "$scratch/test.sqlite3"
```

From another terminal, run the HTTP evaluation, guest concurrency check, and Python suite.

```sh
.venv/bin/python -m evaluations.release http://127.0.0.1:8765
PLANNER_ENV_FILE=/dev/null .venv/bin/python -m evaluations.stress
PLANNER_ENV_FILE=/dev/null .venv/bin/python -m unittest discover -s tests -q
```

Run `.venv/bin/python -m evaluations.release_quality` with OpenAI configured for the model benchmark. It uses four synthetic Spring 2027 profiles, GPT-6 Sol medium for One Shot, and both blind judge orders for each comparison. Results vary with public catalog availability and judge order.
