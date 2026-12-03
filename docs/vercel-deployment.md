# Vercel Hobby deployment

The student planner runs as one FastAPI app with the compiled React UI on the same origin. Vercel builds the frontend through `pyproject.toml` and uses `app.py` as the FastAPI entry point. The function allows up to 120 seconds, within Hobby's 300-second limit with Fluid Compute enabled. Use a personal, non-commercial Hobby project. OpenAI usage is billed separately by OpenAI. [FastAPI on Vercel](https://vercel.com/docs/frameworks/backend/fastapi) · [Vercel Hobby](https://vercel.com/docs/plans/hobby) · [Function duration](https://vercel.com/docs/functions/configuring-functions/duration)

## Import and configure the project

1. Import the GitHub repository in your Vercel account. Use the repository root and the FastAPI framework preset. Keep Fluid Compute enabled. The repository defines the build command. Leave Vercel's output directory unset.
2. Set the variables below for Production. For a preview deployment, supply the corresponding preview database and auth settings. Keep server credentials in Vercel environment variables.
3. Use a Supabase database with the planner schema and a seeded Spring 2027 course catalog. For an existing planner database, apply `20261203202036_add_coursework_preferences.sql` before deploying the app. For a new database, apply all SQL migrations under `supabase/migrations/` in version order. The catalog importer can load a saved Course Directory export if the live endpoint redirects to Columbia sign-in. See [database schema and catalog behavior](planner-system.md).
4. Enable the Google provider in Supabase Auth. Set the Supabase Site URL to your deployed app URL and allow that exact origin with a trailing slash as a redirect URL. Register the Supabase project’s Google callback URL in your Google OAuth client and enter its credentials in Supabase. Add preview origins individually if you need preview logins. [Google OAuth setup](https://supabase.com/docs/guides/auth/social-sign-in/auth-google) · [Supabase redirect URLs](https://supabase.com/docs/guides/auth/redirect-urls)

The React login screen reads the project URL and publishable key from the backend’s session configuration. Google Calendar uses a separate consent flow.

| Environment variable | Value |
|---|---|
| `SUPABASE_URL` | HTTPS Supabase project URL |
| `SUPABASE_PUBLISHABLE_KEY` | Supabase publishable key or legacy `anon` key |
| `PLANNER_CATALOG_DATABASE_URL` | Supabase Postgres connection URI. The transaction pooler provides IPv4 access for short-lived serverless connections. |
| `OPENAI_API_KEY` | Server-side key for model-backed chat, One Shot and Evaluate |

The browser receives only the Supabase URL and publishable key. The backend verifies each bearer token and scopes database access to that student. The database connection uses TLS verification. [Supabase connection pooling](https://supabase.com/docs/guides/database/connecting-to-postgres/pooling-and-limits)

## Check the deployment

After deployment, open `/health` and check that it reports `live_catalog: true`. At the app URL, sign in with Google and confirm the account email appears on desktop. Save a profile with a workload preference and ask for a plan. Check that the preference and evidence appear in **Score and alternatives**. Open and download a trace, refresh to confirm the saved profile remains available, then sign out to check that the login screen returns.

The hosted app persists traces in Supabase. Local trace files are available through the localhost runner. Vercel Hobby accepts request bodies up to 4.5 MB, so the hosted transcript control accepts PDFs with selectable text up to 4 MB. The localhost runner supports the larger file limit and OCR for images and scans. [Vercel function limits](https://vercel.com/docs/functions/limitations)
