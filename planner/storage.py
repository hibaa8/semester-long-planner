import os
import sqlite3
from contextlib import closing, contextmanager
from contextvars import ContextVar
from pathlib import Path
from threading import RLock
from uuid import UUID

from pydantic import Field, TypeAdapter

from .comparison import OneShotResult
from .policy_retrieval import PolicyQuery
from .schema import (
    ChatInput, ChatResult, EmailContext, EmailDraft, PlanInput, PlanView, ProfileSettings, ScheduleDraft, ScheduleResult, Selection,
    SemesterUpdate, StrictModel, TermSnapshot,
)


class PlanRecord(StrictModel):
    result: ScheduleResult
    inputs: PlanInput
    snapshot: TermSnapshot
    revision: int = 0
    selected: ScheduleResult | None = None
    pending: tuple[ScheduleResult, PlanInput, TermSnapshot] | None = None
    approvals: dict[UUID, tuple[Selection, PlanView]] = Field(default_factory=dict)
    drop_courses: list[str] = Field(default_factory=list)
    drop_from: tuple[UUID, int] | None = None
    locked_from: tuple[UUID, int] | None = None
    locked_section_ids: list[str] = Field(default_factory=list)
    calendar_pending: list[dict] = Field(default_factory=list)
    calendar_cleanup: dict[str, int] | None = None

    def view(self) -> PlanView:
        return PlanView(plan=self.selected or self.result, revision=self.revision, term=self.inputs.term,
                        selected_candidate_id=(self.selected.recommended.candidate.id
                                               if self.selected else None),
                        pending_repair=self.pending[0] if self.pending else None,
                        calendar_cleanup=self.calendar_cleanup)


class Conversation(StrictModel):
    draft: dict = Field(default_factory=dict)
    profile: PlanInput | None = None
    revision: int = 0
    plan_id: UUID | None = None
    prior_plan_ids: list[UUID] = Field(default_factory=list, max_length=4)
    review_course: str | None = None
    review_instructor: str | None = None
    review_term: str | None = None
    awaiting_review_course: bool = False
    last_drop: EmailContext | None = None
    last_course: str | None = None
    last_policy: PolicyQuery | None = None


class SQLiteStore:
    adapters = {
        "plans": TypeAdapter(PlanRecord),
        "active_plan": TypeAdapter(UUID),
        "one_shots": TypeAdapter(OneShotResult),
        "comparisons": TypeAdapter(dict),
        "profiles": TypeAdapter(ProfileSettings),
        "schedule_drafts": TypeAdapter(ScheduleDraft),
        "conversations": TypeAdapter(Conversation),
        "messages": TypeAdapter(tuple[ChatInput, ChatResult]),
        "events": TypeAdapter(SemesterUpdate),
        "traces": TypeAdapter(dict),
        "email_drafts": TypeAdapter(EmailDraft),
        "calendar_states": TypeAdapter(dict),
        "calendar_connections": TypeAdapter(dict),
    }

    def __init__(self, path: str | Path):
        if str(path) != ":memory:":
            path = Path(path).expanduser()
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd = os.open(path, os.O_CREAT | os.O_WRONLY, 0o600)
            os.close(fd)
        self.lock = RLock()
        self.db = sqlite3.connect(path, isolation_level=None, check_same_thread=False, timeout=5)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS records (
                seq INTEGER PRIMARY KEY,
                kind TEXT NOT NULL,
                owner TEXT NOT NULL,
                record_id TEXT NOT NULL,
                data TEXT NOT NULL,
                UNIQUE(kind, owner, record_id)
            )
        """)

    @contextmanager
    def transaction(self):
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                yield
                self.db.commit()
            except BaseException:
                self.db.rollback()
                raise

    def get(self, kind, owner, record_id):
        with self.lock:
            row = self.db.execute(
                "SELECT data FROM records WHERE kind=? AND owner=? AND record_id=?",
                (kind, str(owner), str(record_id)),
            ).fetchone()
        return self.adapters[kind].validate_json(row[0]) if row else None

    def put(self, kind, owner, record_id, data):
        payload = self.adapters[kind].dump_json(data).decode()
        with self.lock:
            self.db.execute(
                """INSERT INTO records(kind, owner, record_id, data) VALUES(?, ?, ?, ?)
                   ON CONFLICT(kind, owner, record_id) DO UPDATE SET data=excluded.data""",
                (kind, str(owner), str(record_id), payload),
            )

    def for_owner(self, kind, owner, *, limit=-1):
        with self.lock:
            rows = self.db.execute(
                "SELECT data FROM records WHERE kind=? AND owner=? ORDER BY seq DESC LIMIT ?",
                (kind, str(owner), limit),
            ).fetchall()
        return [self.adapters[kind].validate_json(row[0]) for row in rows]

    def recent_chats(self, owner):
        with self.lock:
            return self.db.execute("""
                SELECT json_extract(data, '$[1].conversation_id'), json_extract(data, '$[0].message')
                FROM records
                WHERE seq IN (
                    SELECT MAX(seq) FROM records WHERE kind='messages' AND owner=?
                    GROUP BY json_extract(data, '$[1].conversation_id')
                )
                ORDER BY seq DESC LIMIT 12
                """, (str(owner),)).fetchall()

    def chat_turns(self, owner, conversation_id):
        with self.lock:
            rows = self.db.execute("""
                SELECT data FROM records
                WHERE kind='messages' AND owner=? AND json_extract(data, '$[1].conversation_id')=?
                ORDER BY seq DESC LIMIT 20
                """, (str(owner), str(conversation_id))).fetchall()
        return [self.adapters["messages"].validate_json(row[0]) for row in reversed(rows)]

    def delete(self, kind, owner, record_id):
        with self.lock:
            self.db.execute("DELETE FROM records WHERE kind=? AND owner=? AND record_id=?",
                            (kind, str(owner), str(record_id)))

    def close(self):
        with self.lock:
            self.db.close()


class PostgresStore:
    """Persist server-only state through the Supabase database connection."""

    adapters = SQLiteStore.adapters

    def __init__(self, catalog):
        self.catalog = catalog
        self.connection = ContextVar("planner_postgres_connection", default=None)

    @contextmanager
    def transaction(self):
        if self.connection.get() is not None:
            yield
            return
        # Match the SQLite store's serialized write transactions across server processes.
        with closing(self.catalog.connect()) as conn, conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(hashtext('planner.run_state'))")
            token = self.connection.set(conn)
            try:
                yield
            finally:
                self.connection.reset(token)

    @contextmanager
    def cursor(self, *, write=False):
        active = self.connection.get()
        if active is not None:
            with active.cursor() as cursor:
                yield cursor
        elif write:
            with self.transaction(), self.cursor() as cursor:
                yield cursor
        else:
            with closing(self.catalog.connect()) as conn, conn.cursor() as cursor:
                yield cursor

    def get(self, kind, owner, record_id):
        with self.cursor() as cursor:
            cursor.execute("SELECT data::text FROM planner.run_state WHERE kind=%s AND owner=%s AND record_id=%s",
                           (kind, str(owner), str(record_id)))
            row = cursor.fetchone()
        return self.adapters[kind].validate_json(row[0]) if row else None

    def put(self, kind, owner, record_id, data):
        payload = self.adapters[kind].dump_json(data).decode()
        with self.cursor(write=True) as cursor:
            cursor.execute("""
                INSERT INTO planner.run_state(kind, owner, record_id, data) VALUES (%s, %s, %s, %s::jsonb)
                ON CONFLICT(kind, owner, record_id) DO UPDATE SET data=excluded.data
                """, (kind, str(owner), str(record_id), payload))

    def for_owner(self, kind, owner, *, limit=-1):
        with self.cursor() as cursor:
            cursor.execute("""
                SELECT data::text FROM planner.run_state WHERE kind=%s AND owner=%s
                ORDER BY seq DESC LIMIT %s
                """, (kind, str(owner), None if limit == -1 else limit))
            return [self.adapters[kind].validate_json(row[0]) for row in cursor.fetchall()]

    def recent_chats(self, owner):
        with self.cursor() as cursor:
            cursor.execute("""
                SELECT data->1->>'conversation_id' AS conversation_id, data->0->>'message' AS message
                FROM planner.run_state
                WHERE seq IN (
                    SELECT MAX(seq) FROM planner.run_state WHERE kind='messages' AND owner=%s
                    GROUP BY data->1->>'conversation_id'
                )
                ORDER BY seq DESC LIMIT 12
                """, (str(owner),))
            return cursor.fetchall()

    def chat_turns(self, owner, conversation_id):
        with self.cursor() as cursor:
            cursor.execute("""
                SELECT data::text FROM planner.run_state
                WHERE kind='messages' AND owner=%s AND data->1->>'conversation_id'=%s
                ORDER BY seq DESC LIMIT 20
                """, (str(owner), str(conversation_id)))
            return [self.adapters["messages"].validate_json(row[0]) for row in reversed(cursor.fetchall())]

    def delete(self, kind, owner, record_id):
        with self.cursor(write=True) as cursor:
            cursor.execute("DELETE FROM planner.run_state WHERE kind=%s AND owner=%s AND record_id=%s",
                           (kind, str(owner), str(record_id)))

    def close(self):
        # Connections are opened and closed by each context manager.
        pass
