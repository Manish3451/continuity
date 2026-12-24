"""Call handoff to Earshot: Earshot runs the phone call, Continuity checks and applies the result.

Contract: docs/EARSHOT_HANDOFF.md (sections 1, 3 and 4).

    Continuity (:8010)                                  Earshot (:8000)
    POST /api/tasks/{task_id}/earshot
      └─ create_job(task) ── POST /api/handoff/jobs ──▶ stores the job
         store.put_job(job_id → task)  ◀── {job_id, url}
    browser opens url in a new tab ───────────────────▶ the user plays the dispatcher
    POST /api/integrations/earshot/events ◀─────────── on every confirmation + once when the call ends
      ├─ check X-Handoff-Secret          (unset → 503, missing/wrong → 401)
      ├─ upsert CallRecord "earshot-<job_id>" (transcript so far)
      ├─ "confirmation": type allowed? quote in a party turn? already applied?
      │                   └─ apply_confirmation() ─▶ load updated, audit "carrier:<name>"
      └─ "ended": close the record; no outcome → task RETRY (same as an in-app call)

Continuity is the source of truth: it re-checks every quote itself, so Earshot cannot
"invent" a confirmation. Secrets are only compared, never logged or returned.
"""

from __future__ import annotations

import hmac
import logging
import secrets
from datetime import datetime
from typing import Any

import httpx
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from app import config
from app.api import service
from app.calls.case import broker_name, opening_line
from app.followup.models import CallRecord, CallTurn, Confirmation, ConfirmationType, FollowUpTask, TaskStatus, now
from app.followup.resolve import apply_confirmation
from app.store import LoadState, Store, get_store

log = logging.getLogger(__name__)

EVENTS_PATH = "/api/integrations/earshot/events"
TIMEOUT_S = 5.0  # creating a job
HEALTH_TIMEOUT_S = 1.0  # the /api/health reachability check
TRANSPORT: httpx.BaseTransport | None = None  # tests put an httpx.MockTransport here: no real network


class NotConfigured(Exception):
    """HANDOFF_SECRET or EARSHOT_URL is missing from .env."""


class EarshotUnavailable(Exception):
    """Earshot did not answer, or answered with an error. The message is safe to show."""


def _cfg(key: str) -> str:
    """One setting from .env (tests replace this function)."""
    return config.get(key)


def _client(timeout: float) -> httpx.Client:
    return httpx.Client(timeout=timeout, transport=TRANSPORT)


# ---------- 1. create a job: Continuity → Earshot ----------


def new_job_id() -> str:
    return "J" + secrets.token_hex(6)  # "J" + 12 hex chars


def job_body(task: FollowUpTask, job_id: str) -> dict[str, Any]:
    """The exact JSON of contract section 1."""
    c = task.contact
    public = _cfg("CONTINUITY_PUBLIC_URL").rstrip("/") or "http://localhost:8010"
    return {
        "job_id": job_id,
        "task_id": task.id,
        "load_id": task.load_id,
        "exception_code": task.exception_code,
        "broker": broker_name(task),
        "contact": {"name": c.name if c else None, "company": c.company if c else None,
                    "phone": c.phone if c else None, "email": c.email if c else None},
        "ask": task.ask,
        "facts": task.model_dump(mode="json")["facts"],
        "allowed": [str(t) for t in task.allowed],
        "opening": opening_line(task),
        "callback_url": public + EVENTS_PATH,
    }


def create_job(store: Store, task_id: str) -> dict[str, str]:
    """Send the task to Earshot, remember job → task. Raises KeyError, NotConfigured, EarshotUnavailable."""
    secret, base = _cfg("HANDOFF_SECRET"), _cfg("EARSHOT_URL").rstrip("/")
    if not secret or not base:
        raise NotConfigured("handoff not configured: set HANDOFF_SECRET and EARSHOT_URL in .env")
    found = store.find_task(task_id)
    if found is None:
        raise KeyError(task_id)
    state, task = found
    job_id = new_job_id()
    try:
        with _client(TIMEOUT_S) as http:
            res = http.post(f"{base}/api/handoff/jobs", json=job_body(task, job_id),
                            headers={"X-Handoff-Secret": secret})
    except httpx.HTTPError as e:
        raise EarshotUnavailable(f"Earshot is not reachable at {base} ({type(e).__name__}). "
                                 "Is it running on that port?") from e
    if res.status_code >= 400:
        raise EarshotUnavailable(f"Earshot answered {res.status_code} when creating the call job: "
                                 f"{res.text[:200]}")
    try:
        data = res.json()
        url = str(data["url"])
    except (ValueError, KeyError, TypeError) as e:
        raise EarshotUnavailable("Earshot answered without a call url.") from e
    store.put_job(job_id, {"task_id": task.id, "load_id": state.load_id, "created_at": now().isoformat()})
    state.log("user", "earshot_job_created", task_id=task.id, job_id=job_id)
    store.save(state)
    # The in-app call: the browser opens Earshot's live-call socket itself (audio both ways), signed in with the
    # same Supabase login as here. ws_url is that socket; the page sends {"type": "start", "case":
    # "freight_followup", "awb": job_id, "voice": ...} and streams the mic.
    ws = "wss://" + base.removeprefix("https://") if base.startswith("https://") else \
        "ws://" + base.removeprefix("http://")
    return {"job_id": str(data.get("job_id") or job_id), "url": url, "ws_url": ws + "/ws/duplex"}


def reachable() -> bool:
    """Is Earshot up? A cheap GET with a 1 s timeout. Never raises."""
    base = _cfg("EARSHOT_URL").rstrip("/")
    if not base:
        return False
    try:
        with _client(HEALTH_TIMEOUT_S) as http:
            http.get(f"{base}/api/rescue/brain")
        return True  # any HTTP answer means the server is there
    except Exception:  # noqa: BLE001 - health must never break
        return False


# ---------- 3. events: Earshot → Continuity ----------


class EventTurn(BaseModel):
    speaker: str
    text: str


class EventCall(BaseModel):
    mode: str = "earshot:text"
    brain: str = "earshot"
    voice: str | None = None
    turns: list[EventTurn] = Field(default_factory=list)
    started_at: datetime | None = None
    ended_at: datetime | None = None


class EventConfirmation(BaseModel):
    type: str
    value: dict[str, Any] = Field(default_factory=dict)
    quote: str = ""


class EarshotEvent(BaseModel):
    job_id: str
    task_id: str | None = None
    load_id: str | None = None
    event: str  # "confirmation" | "ended"
    confirmation: EventConfirmation | None = None
    call: EventCall = Field(default_factory=EventCall)


PARTY = {"party", "customer", "user", "carrier"}  # Earshot's names for the other side
AGENT = {"agent", "assistant", "bot"}


def check_secret(given: str | None) -> None:
    secret = _cfg("HANDOFF_SECRET")
    if not secret:
        raise HTTPException(503, "handoff not configured")
    if not given or not hmac.compare_digest(given.encode(), secret.encode()):
        raise HTTPException(401, "bad or missing X-Handoff-Secret")


def record_id(job_id: str) -> str:
    return f"earshot-{job_id}"


def _turns(call: EventCall, old: CallRecord | None) -> list[CallTurn]:
    """Earshot's turns as CallTurns. A turn we already had keeps its original time."""
    out = []
    for i, t in enumerate(call.turns):
        speaker = "party" if t.speaker in PARTY else "agent" if t.speaker in AGENT else t.speaker
        turn = CallTurn(speaker=speaker, text=t.text)
        if old and i < len(old.turns) and old.turns[i].text == t.text:
            turn.at = old.turns[i].at
        out.append(turn)
    return out


def _upsert_record(state: LoadState, task: FollowUpTask, job_id: str, call: EventCall) -> CallRecord:
    """Create or update the CallRecord for this job, with the transcript Earshot sent."""
    rid = record_id(job_id)
    old = next((c for c in state.calls if c.id == rid), None)
    record = old or CallRecord(id=rid, task_id=task.id, load_id=state.load_id, brain=call.brain, mode=call.mode,
                               started_at=call.started_at or now())
    record.brain, record.mode = call.brain, call.mode
    if call.turns or not record.turns:
        record.turns = _turns(call, old)
    if call.ended_at:
        record.ended_at = call.ended_at
    if old is None:
        state.calls.append(record)
        state.log("earshot", "call_started", call_id=rid, task_id=task.id, mode=call.mode, brain=call.brain)
        if task.status != TaskStatus.RESOLVED:
            task.status = TaskStatus.CALLING
    return record


def _norm(s: str) -> str:
    return " ".join(s.lower().split())


def _quote_turn(record: CallRecord, quote: str) -> int:
    """Index of the (latest) party turn that contains the quote, or -1."""
    q = _norm(quote)
    for i in range(len(record.turns) - 1, -1, -1):
        t = record.turns[i]
        if t.speaker == "party" and q and q in _norm(t.text):
            return i
    return -1


def _reject(state: LoadState, task: FollowUpTask, ctype: str, quote: str, reason: str) -> dict:
    state.log("system", "confirmation_rejected", task_id=task.id, type=ctype, reason=reason, quote=quote,
              source="earshot")
    return {"ok": True, "applied": False, "reason": reason}


def _confirm(state: LoadState, task: FollowUpTask, record: CallRecord, ec: EventConfirmation) -> dict:
    """Validate one confirmation from Earshot, then apply it exactly like an in-app call does."""
    try:
        ctype = ConfirmationType(ec.type)
    except ValueError:
        return _reject(state, task, ec.type, ec.quote, "unknown confirmation type")
    if ctype not in task.allowed:
        return _reject(state, task, ec.type, ec.quote, "type not allowed for this task")
    # Idempotent: the same job + type + quote is applied only once (Earshot may retry a send).
    if any(c.call_id == record.id and c.type == ctype and _norm(c.quote) == _norm(ec.quote)
           for c in task.confirmations):
        return {"ok": True, "applied": False, "reason": "duplicate"}
    c = Confirmation(type=ctype, value=ec.value, quote=ec.quote, turn_index=_quote_turn(record, ec.quote),
                     call_id=record.id, by=task.contact.name if task.contact else None)
    if not service.quote_is_real(record, c):  # the same check the in-app calls use
        return _reject(state, task, ec.type, ec.quote, "quote not found in the party's words")
    record.confirmations.append(c)
    record.outcome = c.type
    apply_confirmation(state, task, c)  # audit "carrier:<name>", load + rules refreshed
    return {"ok": True, "applied": True}


def _end(state: LoadState, task: FollowUpTask, record: CallRecord) -> None:
    if record.status == "ended":
        return  # a repeated "ended" event changes nothing
    record.status = "ended"
    record.ended_at = record.ended_at or now()
    if task.status == TaskStatus.CALLING:  # the call ended without any outcome → call again later
        task.status = TaskStatus.RETRY
    state.log("earshot", "call_ended", call_id=record.id, task_id=task.id,
              outcome=str(record.outcome) if record.outcome else None)


def handle_event(store: Store, ev: EarshotEvent) -> dict:
    """Apply one event. Raises KeyError if the job or its task is unknown."""
    job = store.get_job(ev.job_id)
    if job is None:
        raise KeyError(ev.job_id)
    found = store.find_task(job["task_id"])
    if found is None:
        raise KeyError(job["task_id"])
    state, task = found
    record = _upsert_record(state, task, ev.job_id, ev.call)
    out: dict[str, Any] = {"ok": True}
    if ev.event == "confirmation" and ev.confirmation is not None:
        out = _confirm(state, task, record, ev.confirmation)
    elif ev.event == "ended":
        _end(state, task, record)
    service._save_call(state, record)
    store.save(state)
    return out


# ---------- HTTP routes (included in app/api/routes.py's /api router) ----------

router = APIRouter()


@router.post("/tasks/{task_id}/earshot")
def start_earshot_call(task_id: str) -> dict:
    try:
        return create_job(get_store(), task_id)
    except NotConfigured as e:
        raise HTTPException(503, str(e)) from e
    except KeyError as e:
        raise HTTPException(404, f"no task {task_id}") from e
    except EarshotUnavailable as e:
        raise HTTPException(502, str(e)) from e


@router.post("/integrations/earshot/events")
def earshot_event(ev: EarshotEvent, x_handoff_secret: str | None = Header(default=None)) -> dict:
    check_secret(x_handoff_secret)
    try:
        return handle_event(get_store(), ev)
    except KeyError as e:
        raise HTTPException(404, f"unknown Earshot job {ev.job_id}") from e
