# Semester Planner

An agent-based course planner for Columbia students. It combines completed coursework, degree requirements, interests, and availability to recommend schedules. Students can generate a plan or build one class at a time.

[Open the planner](https://semester-long-planner.vercel.app) · [System design](docs/planner-system.md) · [Evaluation results](docs/student-fit-audit.md)

## Agent architecture

```mermaid
flowchart TD
    accTitle: Semester Planner agent architecture
    accDescr: FastAPI routes authenticated requests to schedule planning, academic research, or the course assistant. A deterministic validator checks proposed schedules. Gmail and Calendar writes require student approval.

    Triage["Student request → Authenticated triage"]

    Triage -->|Plan or revise| Planning["Preferences → Scheduling<br/>Degree rules, history, and availability"]
    Planning --> Validation["Deterministic validator<br/>Prerequisites, credits, and conflicts"]
    Validation -->|Valid candidates| Ranking["Teacher → Evaluation<br/>Match CULPA reviews and rank schedules"]
    Ranking --> Proposal["Student reviews and selects a schedule"]

    Triage -->|Academic question| Research["Academic Research Agent<br/>Cited answers from Columbia policy and catalog sources"]

    Triage -->|Saved-plan help| Assistant["Course Assistant<br/>Follow-up answers and action previews"]
    Assistant -->|Gmail or Calendar write| Approval["Student approval"]

    classDef gate fill:#fff2dd,stroke:#a7691e,color:#38270d;
    class Validation,Approval gate;
```

The FastAPI backend checks prerequisites, credits, and conflicts before ranking candidates. A separate research route answers policy questions from a school- and term-scoped index of Columbia sources. Supabase stores profiles and schedules by account. Gmail sends and Calendar writes require approval of the preview. See the [full request and data flow](docs/full-system-diagram.md).

## What students can do

- Import a PDF or image transcript and review completed courses before saving.
- Generate a schedule, compare alternatives, or build a saved draft one course at a time.
- Ask follow-up questions about a schedule, degree requirements, instructors, and workload evidence.
- Check Google Calendar availability, preview Calendar updates, and edit email drafts before sending.
- Ask which libraries are open now or check a library’s hours on a specific day. [Columbia Libraries hours](https://hours.library.columbia.edu/locations/)

Verified Spring 2027 coverage includes Computer Science, Mechanical Engineering, and Earth and Environmental Engineering in Columbia Engineering. Columbia College and General Studies coverage includes Computer Science, Psychology, and Political Science.

## Run locally

Use Python 3.11+ and Node.js 20.19+ on the 20.x line or 22.12+ on the 22.x line. The demo runs on sample data with no API credentials.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e .
npm --prefix frontend ci
npm --prefix frontend run build
.venv/bin/python -m planner.webdev
```

Open [localhost:8000](http://localhost:8000), load and save the example profile, then choose **Plan my schedule** or **Build one class at a time**.

For live Columbia data and model-assisted chat, set `OPENAI_API_KEY` in an untracked `.env` and run `.venv/bin/python -m planner.webdev --live-catalog --openai-chat`. Set `PLANNER_CATALOG_DATABASE_URL` to use a stored catalog when the live source is unavailable. See the [deployment guide](docs/vercel-deployment.md) for Vercel, Supabase, and Google OAuth setup.

## Evaluation

The Planner and the single-model **One Shot** baseline use the same deterministic validator and are scored by a blind judge. Both passed all hard checks in the [20-profile benchmark](docs/columbia-evaluation-degree-fit.md). The [held-out review](docs/student-fit-audit.md#fresh-profile-check) reports mixed wins and gaps in workload evidence.

```sh
PLANNER_ENV_FILE=/dev/null .venv/bin/python -m unittest discover -s tests
PLANNER_ENV_FILE=/dev/null .venv/bin/python -m evaluations.policies
```
