# Semester Planner — full system diagram

This diagram maps the signed-in deployment. The local demo substitutes SQLite, a synthetic identity, and bundled fixture data where noted below.

![Full system overview](full-system-diagram.png)

```mermaid
flowchart LR
    Student[Student] --> UI

    subgraph Client[Browser · React app]
        UI[Chat · profile · schedule cards · traces · comparison]
        Upload[Transcript review]
        Consent[Connection and approval UI]
        UI --> Upload
        UI --> Consent
    end

    subgraph Hosting[Vercel · one origin]
        Static[Built React assets]
        API[FastAPI /v1 API]
        Static --> UI
    end
    UI -->|Bearer token and requests| API
    Upload -->|PDF or image bytes| API
    Consent -->|Exact preview approval| API

    subgraph Boundary[Server trust boundary]
        Auth[Verify Supabase Auth token<br/>derive student UUID]
        Scope[Owner-scoped reads and writes<br/>refuse prohibited requests before retrieval]
        Trace[Run trace middleware<br/>stage summaries and rejection codes]
        API --> Auth --> Scope --> Triage
        API --> Trace

        Triage{Triage and preference intake<br/>typed OpenAI output or local routing}
        Triage -->|New plan| Pref[Preferences<br/>rank course groups]
        Triage -->|Revise plan| Recheck[Revalidate saved candidates]
        Recheck -->|No valid fit| Pref
        Recheck -->|Valid fit| Teacher
        Pref --> Schedule[Scheduling<br/>up to 10 candidate combinations]
        Schedule --> Validate[Deterministic validator<br/>status · prerequisites · credits<br/>linked sections · repeats · conflicts]
        Validate -->|Valid candidates| Teacher[Teacher<br/>match CULPA to course and instructor]
        Validate -->|No valid plan| Blocked[Blocked result<br/>rejection codes and suggested change]
        Teacher --> Rank[Evaluation<br/>degree · load · preferences<br/>instructor · workload]
        Rank --> Proposal[Draft plan · alternatives · rationale]
        Proposal --> Select[Student selects candidate]
        Select --> Revalidate[Recheck current catalog and constraints]
        Revalidate --> Save[Persist selected plan]

        Triage -->|Academic question| Research[Academic Research<br/>catalog · policy · reviews · restricted public search]
        Research --> Cited[Cited answer or evidence gap]
        Triage -->|Saved plan or semester help| Assistant[Course Assistant<br/>selected plan · semester items]
        Assistant --> Guidance[Grounded answer or action preview]
        Guidance --> Approval{Exact preview approved?}
        Approval -->|Yes, with separate consent| Writes[Gmail send or Calendar write]

        Transcript[Local transcript extraction<br/>reviewed course rows only]
        API --> Transcript --> Profile[Profile save]

        OneShot[One Shot model proposal] --> SharedCheck[Shared deterministic validator]
        SharedCheck --> Judge[Blind A/B judge<br/>same rubric and evidence]
        API --> OneShot
    end

    subgraph Data[Private Supabase Postgres · planner schema]
        Students[(users · preferences)]
        Catalog[(courses · classes snapshots)]
        Plans[(schedules · schedule_classes)]
        State[(run_state<br/>conversations · traces · drafts<br/>semester items · consent state)]
    end
    Auth -. verified UUID .-> Students
    Scope <--> Students
    Scope <--> Plans
    Scope <--> State
    Catalog --> Pref
    Catalog --> Schedule
    Catalog --> Validate
    Catalog --> Research
    Save --> Plans
    Proposal --> State
    Trace --> State
    Profile --> Students
    Assistant --> Plans
    Assistant --> State
    API -->|catalog search| Catalog
    API -->|read traces| State

    subgraph Sources[External sources and services]
        Bulletin[Columbia Bulletin<br/>degree rules and policies]
        Directory[Course Directory<br/>sections, times, seats]
        CULPA[CULPA<br/>matched professor reviews]
        OpenAI[OpenAI<br/>classification, drafting, research,<br/>One Shot and blind judge]
        FreeBusy[Google Calendar FreeBusy<br/>primary calendar only]
        GoogleWrite[Google Gmail and Calendar APIs<br/>separate OAuth scopes]
    end
    Bulletin --> Pref
    Bulletin --> Research
    Directory --> Catalog
    CULPA --> Teacher
    CULPA --> Research
    OpenAI --> Triage
    OpenAI --> Research
    OpenAI --> OneShot
    OpenAI --> Judge
    FreeBusy --> Schedule
    Writes --> GoogleWrite
    Consent -->|OAuth connection| GoogleWrite

    Proposal --> UI
    Blocked --> UI
    Cited --> UI
    Guidance --> UI
    Judge --> UI
    Trace --> UI

    classDef control fill:#eaf1ff,stroke:#2458d3,color:#17243d;
    classDef storage fill:#eef7f2,stroke:#3b8d68,color:#183a2a;
    classDef external fill:#f5f5f7,stroke:#9299a6,color:#262b35;
    classDef gate fill:#fff2dd,stroke:#d28a17,color:#4b3100;
    class Auth,Scope,Validate,Revalidate,SharedCheck,Trace control;
    class Students,Catalog,Plans,State storage;
    class Bulletin,Directory,CULPA,OpenAI,FreeBusy,GoogleWrite external;
    class Triage,Approval gate;
```

## Boundaries and variants

- The browser uses Supabase Auth for sign-in, then sends the bearer token to FastAPI. The backend verifies it and scopes student data to that UUID; browser clients have no direct access to the private `planner` schema.
- Transcript extraction runs locally in the backend process. The uploaded file and grades are not retained; the student reviews extracted course codes before saving them.
- Calendar availability reads only busy intervals from the connected account's primary calendar. Calendar writes and Gmail sends have separate OAuth connections and require approval of the exact preview.
- The current planning pipeline is controlled by Python. OpenAI is used for typed routing, research, drafting, One Shot, and judging where configured; the schedule validator is deterministic Python.
- The local demo runs through the same FastAPI app with a synthetic identity, SQLite student store, and bundled sample catalog. Hosted mode uses Supabase Postgres and term catalog snapshots.

Source map: `app.py`, `planner/api.py`, `planner/chat.py`, `planner/workflow.py`, `planner/storage.py`, `planner/catalog.py`, `planner/sources.py`, `planner/calendar.py`, `planner/mail.py`, `planner/assistant_research.py`, `planner/transcripts.py`, `planner/comparison.py`, and `frontend/src/main.jsx`.
