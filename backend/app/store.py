"""The store: everything we know about each load, kept in memory and saved to SQLite.

    upload / demo / call ──▶ LoadState (one per load) ──save()──▶ data/continuity.db
                                 │                                  ├─ table loads (load_id, json)
                                 │                                  ├─ table files (load_id, filename, bytes)
                                 │                                  └─ table earshot_jobs (job_id, json)
                                 ├─ documents   one DocRecord per file (fields + extracted records)
                                 ├─ overrides   changes agreed on a call (e.g. detention -> $300)
                                 ├─ bundle      rebuilt from documents + overrides
                                 ├─ result      reconcile(bundle)
                                 ├─ resolutions exceptions closed by a person, a call or a new document
                                 └─ tasks, calls, audit

This file only keeps and saves data. The logic that changes a load lives in
app/followup/resolve.py (rules, resolutions) and app/api/service.py (uploads, calls).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from app import config
from app.followup.models import AuditEvent, CallRecord, FollowUpTask, now
from app.models import LoadBundle, LoadException, LoadResult


def db_path() -> Path:
    """data/continuity.db by default; CONTINUITY_DATA_DIR moves the folder (see app/config.py)."""
    return config.data_dir() / "continuity.db"


class DocRecord(BaseModel):
    """One uploaded file and what extraction found in it (the bytes are stored separately)."""

    filename: str
    doc_type: str
    parser: str = ""
    in_scope: float = 1.0
    classifier: str = ""
    fields: dict[str, Any] = Field(default_factory=dict)  # name -> {"value","source","evidence"}
    records: list[dict[str, Any]] = Field(default_factory=list)  # [{"kind": "rate_con", "data": {...}}]
    errors: list[str] = Field(default_factory=list)


class Resolution(BaseModel):
    """Why an exception counts as closed. `exception` is a snapshot taken when it was closed."""

    exception: LoadException
    by: str  # "user:<name>", "carrier:<name>" or "system"
    how: str  # "person" | "confirmation" | "documents"
    note: str = ""
    at: datetime = Field(default_factory=now)


class LoadState(BaseModel):
    load_id: str
    demo: bool = False
    documents: list[DocRecord] = Field(default_factory=list)
    overrides: dict[str, Any] = Field(default_factory=dict)
    bundle: LoadBundle | None = None
    result: LoadResult | None = None
    resolutions: dict[str, Resolution] = Field(default_factory=dict)  # exception code -> resolution
    tasks: list[FollowUpTask] = Field(default_factory=list)
    calls: list[CallRecord] = Field(default_factory=list)
    audit: list[AuditEvent] = Field(default_factory=list)
    updated_at: datetime = Field(default_factory=now)

    def task(self, task_id: str) -> FollowUpTask | None:
        return next((t for t in self.tasks if t.id == task_id), None)

    def log(self, actor: str, action: str, **detail: Any) -> AuditEvent:
        event = AuditEvent(load_id=self.load_id, actor=actor, action=action, detail=detail)
        self.audit.append(event)
        return event


class Store:
    """In-memory dict of LoadState, written through to a SQLite file on every save()."""

    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path is not None else db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.loads: dict[str, LoadState] = {}
        self.jobs: dict[str, dict[str, Any]] = {}  # Earshot handoff job id -> {"task_id", "load_id", ...}
        with self._db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS loads (load_id TEXT PRIMARY KEY, json TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS files "
                       "(load_id TEXT, filename TEXT, data BLOB, PRIMARY KEY (load_id, filename))")
            db.execute("CREATE TABLE IF NOT EXISTS earshot_jobs (job_id TEXT PRIMARY KEY, json TEXT)")
            for job_id, text in db.execute("SELECT job_id, json FROM earshot_jobs"):
                self.jobs[job_id] = json.loads(text)
            for (text,) in db.execute("SELECT json FROM loads"):
                state = LoadState.model_validate_json(text)
                self.loads[state.load_id] = state

    def _db(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    # ---------- loads ----------

    def get(self, load_id: str) -> LoadState | None:
        return self.loads.get(load_id)

    def all(self) -> list[LoadState]:
        return sorted(self.loads.values(), key=lambda s: s.load_id)

    def save(self, state: LoadState) -> None:
        state.updated_at = now()
        self.loads[state.load_id] = state
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO loads VALUES (?, ?)", (state.load_id, state.model_dump_json()))

    def find_task(self, task_id: str) -> tuple[LoadState, FollowUpTask] | None:
        for state in self.loads.values():
            task = state.task(task_id)
            if task:
                return state, task
        return None

    def clear(self) -> None:
        self.loads.clear()
        with self._db() as db:
            db.execute("DELETE FROM loads")
            db.execute("DELETE FROM files")

    # ---------- Earshot handoff jobs (kept across a demo reset: task ids are stable) ----------

    def put_job(self, job_id: str, job: dict[str, Any]) -> None:
        self.jobs[job_id] = job
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO earshot_jobs VALUES (?, ?)", (job_id, json.dumps(job)))

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        return self.jobs.get(job_id)

    # ---------- original file bytes (for the document preview) ----------

    def put_file(self, load_id: str, filename: str, data: bytes) -> None:
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?)", (load_id, filename, data))

    def get_file(self, load_id: str, filename: str) -> bytes | None:
        with self._db() as db:
            row = db.execute("SELECT data FROM files WHERE load_id = ? AND filename = ?",
                             (load_id, filename)).fetchone()
        return row[0] if row else None


_store: Store | None = None


def get_store() -> Store:
    """The one store the app uses. Tests swap it with set_store(Store(tmp_path / "t.db"))."""
    global _store
    if _store is None:
        _store = Store()
    return _store


def set_store(store: Store) -> None:
    global _store
    _store = store
