import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from threading import RLock
from uuid import UUID

from pydantic import Field, TypeAdapter

from .comparison import OneShotResult
from .schema import (
    ChatInput, ChatResult, EmailDraft, PlanInput, PlanView, ProfileSettings, ScheduleResult, Selection,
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

    def view(self) -> PlanView:
        return PlanView(plan=self.selected or self.result, revision=self.revision,
                        selected_candidate_id=(self.selected.recommended.candidate.id
                                               if self.selected else None),
                        pending_repair=self.pending[0] if self.pending else None)


class Conversation(StrictModel):
    draft: dict = Field(default_factory=dict)
    profile: PlanInput | None = None
    revision: int = 0
    plan_id: UUID | None = None


class SQLiteStore:
    adapters = {
        "plans": TypeAdapter(PlanRecord),
        "one_shots": TypeAdapter(OneShotResult),
        "profiles": TypeAdapter(ProfileSettings),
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

    def delete(self, kind, owner, record_id):
        with self.lock:
            self.db.execute("DELETE FROM records WHERE kind=? AND owner=? AND record_id=?",
                            (kind, str(owner), str(record_id)))

    def close(self):
        with self.lock:
            self.db.close()
