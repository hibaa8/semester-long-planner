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

Open [http://localhost:8000](http://localhost:8000). Click **Load example**, click **Save profile**, then send **Plan my schedule**. Expand **View trace** beneath the result to see which stages ran, what evidence they used, and why the planner selected the schedule. JSON traces are also saved under `traces/`. Select a proposal to see its weekly meetings under **Current schedule**.

To make your own schedule, select **Build one class at a time**. Search by course code, title, topic, or instructor, or leave the search blank for suggestions based on your profile. The draft saves each change for your planning term. Select **Review draft** to check the full schedule before making it your current schedule.

Keep the terminal open while testing. Press **Ctrl+C** to stop the server. Pass `--port 8001` if port 8000 is in use. Rebuild the frontend after editing it, then refresh the browser.

### Use Columbia data and OpenAI chat

Set `OPENAI_API_KEY` in an untracked `.env` at the repository root. If you have access to a stored catalog, set `PLANNER_CATALOG_DATABASE_URL` for the Postgres fallback. You can also point `PLANNER_DIRECTORY_BACKUP` to a local Course Directory JSON export.

```sh
.venv/bin/python -m planner.webdev --live-catalog --openai-chat
```

Stop the demo server first if it’s using the same port. Try **“Plan my schedule. I prefer discussion-based classes.”** to test teaching-style preferences.

Verified Spring 2027 planning covers **Computer Science** in Columbia Engineering, Columbia College, and General Studies, **Mechanical Engineering** and **Earth and Environmental Engineering** in Columbia Engineering, and **Psychology** and **Political Science** in Columbia College and General Studies. Choose your school as well as your major in the profile. The planner combines the corresponding Bulletin rules with sections for the requested term. Other programs need a verified ruleset, and other terms need both section data and verified instructional dates. See the [planner guide](docs/planner-system.md) for the sources and coverage limits.

Scroll below chat to see the **One Shot prompt**. Once you have a planner schedule and OpenAI is configured, click **One Shot**, then **Evaluate** to see both schedules, rubric scores, and the winner. The **Evaluations** tab shows the published benchmark and synthetic student cases.

The [ten-student workload evaluation](docs/workload-evaluation.md) reports hard validation, workload evidence coverage, both A/B judge orders, and guest-state stress testing.

The localhost runner uses `.planner/web-test.sqlite3` for student data and a local test identity. The signed-in service uses Supabase Auth and the private Postgres `planner` schema. Use the localhost runner for development on your own machine.

In the planning profile, **Preferred workload** sets a target for the mix of demanding courses. The recommendation’s rubric shows the workload score and explains how much evidence was available.

### Run from Terminal

```sh
.venv/bin/python -m planner.cli --demo-plan
.venv/bin/python -m unittest discover -s tests
```

## Architecture

See the [full system diagram](docs/full-system-diagram.md) for the deployed request paths, data stores, external services, approvals, and local demo variant.

```mermaid
flowchart TD
    Chat["Student message in React chat"] --> Triage["FastAPI · Triage and preference intake"]

    Triage -->|"New schedule or different term"| Pref["Preferences Agent<br/>Profile, degree progress, interests and availability"]
    Pref --> Schedule["Scheduling Agent<br/>Generate up to ten candidates"]
    Schedule --> Validate["Validator<br/>Remove invalid schedules"]
    Validate --> Teacher["Teacher Agent<br/>Attach instructor and CULPA evidence"]
    Teacher --> Rank["Evaluation Agent<br/>Rank and explain viable schedules"]
    Rank --> Proposal["Draft recommendation and alternatives<br/>Student selects a schedule explicitly"]

    Triage -->|"Change an existing schedule"| Recheck["Revalidate existing candidates<br/>against the requested changes"]
    Recheck --> Match{"Does a valid candidate fit?"}
    Match -->|"Yes · reuse it"| Teacher
    Match -->|"No · run the full pipeline"| Pref

    Triage -->|"Catalog, policy or review question"| Research["Academic Research Agent<br/>Catalog, policy, CULPA and public Columbia evidence"]
    Research --> Evidence["Cited academic answer"]
    Triage -->|"Saved plan or semester question"| Assistant["Course Assistant<br/>Read selected plan and saved semester items"]
    Assistant --> Guidance["Grounded answer or email / Calendar preview"]
```

- **React frontend** in `frontend/` provides chat, profile and transcript intake, schedule results, trace inspection, and the side-by-side comparison.
- **FastAPI backend** in `planner/api.py` validates requests, scopes student records to the session, and orchestrates planning and follow-ups.
- **New schedule requests** use the full planning pipeline. The Validator checks prerequisites, credits, and conflicts. The Teacher Agent attaches evidence to all valid candidates, then Evaluation ranks them.
- **The Academic Research Agent** answers catalog, policy, and review questions using registered sources, course-and-instructor-matched CULPA reviews, and restricted public Columbia search.
- **The Course Assistant** answers saved-plan and semester-item questions and prepares email or Calendar previews.
- **Explicit changes** such as “add another class” go to the Validator. If existing candidates cannot satisfy the request, the scheduling workflow can search again. Proposals, email sends, and Calendar exports require student approval.
- **Data and evidence** come from the Columbia Bulletin, Course Directory, stored catalog snapshots when needed, and CULPA. **One Shot** generates a separate proposal, and the **Blind Judge** compares the two schedules against the same rubric after validation.

See [system architecture, database schema, and guardrails](docs/planner-system.md) and the [20-profile evaluation](docs/columbia-evaluation-degree-fit.md).

## Deploy on Vercel Hobby

Import the repository with its root directory set to the repository root. The FastAPI entry point serves the React build and the API from one origin. Leave Fluid Compute enabled. See the [Vercel setup and verification guide](docs/vercel-deployment.md) for the required environment variables, database migrations and Google sign-in setup.
