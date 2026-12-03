# Semester Planner

Plan a Columbia semester around degree progress, availability, academic interests, and instructor preferences. The React interface lets you save a profile, ask for a schedule, inspect alternatives and run traces, and compare the recommendation with a one-shot model proposal.

## Run on localhost

You’ll need Python 3.11+ and Node.js 20.19+ on the 20.x line or 22.12+. From the repository root, install the dependencies and build the frontend.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e .
npm --prefix frontend ci
npm --prefix frontend run build
```

Start the demo with bundled sample course data and local chat routing. The demo needs no API credentials.

```sh
.venv/bin/python -m planner.webdev
```

Open [http://localhost:8000](http://localhost:8000). Click **Load example**, click **Save Profile**, then send **Plan my schedule**. Expand **View trace** beneath the result to see which stages ran, what evidence they used, and why the planner selected the schedule. JSON traces are also saved under `traces/`.

Keep the terminal open while testing. Press **Ctrl+C** to stop the server. Pass `--port 8001` if port 8000 is in use. Rebuild the frontend after editing it, then refresh the browser.

### Use Columbia data and OpenAI chat

Set `OPENAI_API_KEY` in an untracked `.env` at the repository root. If you have access to a stored catalog, set `PLANNER_CATALOG_DATABASE_URL` for the Postgres fallback. You can also point `PLANNER_DIRECTORY_BACKUP` to a local Course Directory JSON export.

```sh
.venv/bin/python -m planner.webdev --live-catalog --openai-chat
```

Stop the demo server first if it’s using the same port. Live schedule generation currently covers Spring 2027 for SEAS Computer Science and Columbia College Psychology and Political Science. Try **“Plan my schedule. I prefer discussion-based classes.”** to test teaching-style preferences.

Scroll below chat to see the **One Shot prompt**. Once you have a planner schedule and OpenAI is configured, click **One Shot**, then **Evaluate** to see both schedules, rubric scores, and the winner. The shared benchmark below reads the published synthetic evaluation report when the page loads.

The localhost runner uses `.planner/web-test.sqlite3` for student data and a local test identity. The signed-in service uses Supabase Auth and the private Postgres `planner` schema. Use the localhost runner for development on your own machine.

### Run from Terminal

```sh
.venv/bin/python -m planner.cli --demo-plan
.venv/bin/python -m unittest discover -s tests
```

## Architecture

- **React frontend** in `frontend/` provides chat, profile and transcript intake, schedule results, trace inspection, and the side-by-side comparison.
- **FastAPI backend** in `planner/api.py` validates requests, scopes student records to the session, and orchestrates planning and follow-ups.
- **Triage** sends new planning requests through **Preferences → Scheduling → Validator → Teacher → Evaluation**. The validator removes schedules that fail hard checks such as prerequisites, credits, or time conflicts. The Teacher Agent attaches section-specific instructor evidence to all valid candidates. Evaluation ranks them and explains the recommendation and alternatives.
- **Semester Assistant** handles questions about a student’s current classes, deadlines, workload, and policies. Schedule revisions can revalidate and re-rank existing candidates before generating new ones.
- **Data and evidence** come from the Columbia Bulletin, Course Directory, stored catalog snapshots when needed, and CULPA. **One Shot** generates a separate proposal, and the **Blind Judge** compares the two schedules against the same rubric after validation.

See [system architecture, database schema, and guardrails](docs/planner-system.md) and the [20-profile evaluation](docs/columbia-evaluation-degree-fit.md).
