"""What the API does, without the HTTP part: uploads, call handling, and the JSON shapes.

    files ──ingest()──▶ parse ─▶ scope ─▶ extract (free label rules) ─▶ LoadState per load id
                                                                         └─ resolve.refresh() ─▶ save

    start_call(task) ──▶ CallSession.start()            (Builder B's agent, app/calls/session.py)
    call_turn(text)  ──▶ session.turn(text) ──▶ new confirmations ──▶ resolve.apply_confirmation ─▶ save
    end_call()       ──▶ session.end()

    summary(state) / detail(state) ──▶ the exact JSON shapes in docs/CONTRACT.md

Extraction here uses mode "rules" (free) unless EXTRACT_MODE in .env says otherwise, so an upload
never makes a paid LLM call by surprise.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app import config
from app.api import views
from app.extraction.extract import extract
from app.extraction.parsers import ParseError, parse_file
from app.extraction.scope import upload_scope
from app.followup.models import CallRecord, Confirmation, ConfirmationType, FollowUpTask, TaskStatus
from app.followup.resolve import apply_confirmation, is_open, load_status, refresh
from app.pipeline import load_key
from app.store import DocRecord, LoadState, Store

# ---------- uploads ----------


def _file_entry(filename: str, doc_type: str, in_scope: bool, classifier: str, errors: list[str],
                parser: str = "", scope_score: float | None = None, fields: int = 0, pages: int = 0) -> dict:
    """One row per uploaded file: what it is, how it was read, and anything that went wrong."""
    return {"filename": filename, "doc_type": doc_type, "in_scope": in_scope, "classifier": classifier,
            "errors": errors, "parser": parser, "scope_score": scope_score, "fields": fields, "pages": pages}


def _state_for(store: Store, load_id: str, demo: bool) -> LoadState:
    """Find the load (ids match ignoring case, spaces and dashes) or create it."""
    for state in store.all():
        if load_key(state.load_id) == load_key(load_id):
            return state
    return LoadState(load_id=load_id, demo=demo)


def _add_document(state: LoadState, doc: DocRecord) -> None:
    """A file with the same name replaces the old one (a corrected copy), otherwise it is added."""
    state.documents = [d for d in state.documents if d.filename != doc.filename] + [doc]


def ingest(store: Store, files: dict[str, bytes], demo: bool = False, actor: str = "system") -> dict:
    """Read files, merge them into their loads, re-run the rules. Returns a BatchSummary."""
    out = {"loads": [], "dropped": [], "unassigned": [], "files": []}
    touched: dict[str, tuple[LoadState, list[str]]] = {}
    mode = config.get("EXTRACT_MODE", "rules")
    for name, data in files.items():
        try:
            doc = parse_file(name, data)
        except ParseError as e:
            out["files"].append(_file_entry(name, "unknown", False, "none", [str(e)]))
            continue
        scope = upload_scope(doc, use_llm="llm" in mode)
        if not scope.keep:
            out["dropped"].append(name)
            out["files"].append(_file_entry(name, scope.doc_type, False, scope.classifier, [],
                                            doc.parser, scope.in_scope, 0, len(doc.pages)))
            continue
        ex = extract(doc, scope.doc_type, mode=mode)
        out["files"].append(_file_entry(name, scope.doc_type, True, scope.classifier, list(ex.errors),
                                        doc.parser, scope.in_scope, len(ex.fields), len(doc.pages)))
        if not ex.records:
            out["unassigned"].append(name)
            continue
        by_load: dict[str, list] = {}
        for rec in ex.records:
            by_load.setdefault(rec.load_id, []).append(rec)
        for load_id, recs in by_load.items():
            state = _state_for(store, load_id, demo)
            _add_document(state, DocRecord(
                filename=name, doc_type=scope.doc_type, parser=doc.parser, in_scope=scope.in_scope,
                classifier=scope.classifier, errors=list(ex.errors),
                fields={k: v.model_dump(mode="json") for k, v in ex.fields.items()},
                records=[{"kind": type(r).__name__, "data": r.model_dump(mode="json")} for r in recs]))
            store.put_file(state.load_id, name, data)
            store.loads[state.load_id] = state
            touched.setdefault(state.load_id, (state, []))[1].append(name)
    for state, names in touched.values():
        state.log(actor, "documents_uploaded", files=names)
        refresh(state)
        store.save(state)
    out["loads"] = [summary(s) for s, _ in touched.values()]
    return out


# ---------- the JSON shapes ----------


def summary(state: LoadState) -> dict:
    b, r = state.bundle, state.result
    status = load_status(state)
    customer_total = r.customer_total if r else 0.0
    return {
        "load_id": state.load_id,
        "customer": b.record.customer if b and b.record else None,
        "carrier": b.rate_con.carrier_name if b and b.rate_con else None,
        "status": status,
        "open_exceptions": sum(1 for e in (r.exceptions if r else []) if is_open(state, e)),
        "open_tasks": sum(1 for t in state.tasks if t.status != TaskStatus.RESOLVED),
        "customer_total": customer_total,
        "carrier_total": r.carrier_total if r else 0.0,
        "margin": r.margin if r else 0.0,
        "at_risk": customer_total if status == "exceptions" else 0.0,
        **views.money(state),  # held_total, ready_total: only the lines that are really blocked
        "updated_at": state.updated_at.isoformat(),
    }


def _resolution_text(state: LoadState, code: str) -> str | None:
    res = state.resolutions.get(code)
    if res is None:
        return None
    return f"{res.how} by {res.by}" + (f": {res.note}" if res.note else "")


def _exception_rows(state: LoadState) -> list[dict]:
    """Current exceptions first, then ones that were resolved and no longer fire (kept as history)."""
    tasks = {t.exception_code: t.id for t in state.tasks}
    current = list(state.result.exceptions if state.result else [])
    firing = {e.code for e in current}
    history = [res.exception for code, res in state.resolutions.items() if code not in firing]
    rows = []
    for exc in current + history:
        rows.append({**exc.model_dump(mode="json"), "resolved": exc.code in state.resolutions,
                     "resolution": _resolution_text(state, exc.code), "task_id": tasks.get(exc.code)})
    return rows


def detail(state: LoadState) -> dict:
    r = state.result
    return {
        "summary": summary(state),
        "exceptions": _exception_rows(state),
        "customer_invoice": [x.model_dump(mode="json") for x in (r.customer_invoice if r else [])],
        "carrier_pay": [x.model_dump(mode="json") for x in (r.carrier_pay if r else [])],
        "documents": [d.model_dump(mode="json", exclude={"records"}) for d in state.documents],
        "tasks": [t.model_dump(mode="json") for t in state.tasks],
        "calls": [c.model_dump(mode="json") for c in state.calls],
        "audit": [a.model_dump(mode="json") for a in state.audit],
        "line_items": views.line_items(state),
        "checks": views.checks(state),
        "activity": views.activity(state),
    }


def load_summary_text(state: LoadState) -> str:
    """One paragraph about the load, for the call agent's context."""
    b, s = state.bundle, summary(state)
    parts = [f"Load {state.load_id}"]
    if b and b.record:
        parts.append(f"for customer {b.record.customer}, delivered {b.record.delivery_date}")
    if b and b.rate_con:
        parts.append(f"hauled by {b.rate_con.carrier_name} at ${b.rate_con.linehaul:,.2f} linehaul")
    issues = "; ".join(f"{e.code}: {e.message}" for e in (state.result.exceptions if state.result else [])
                       if is_open(state, e))
    return ", ".join(parts) + f". Carrier pay ${s['carrier_total']:,.2f}. Open issues: {issues or 'none'}."


# ---------- calls (Builder B's CallSession) ----------


def pick_brain(requested: str) -> str:
    """Paid calls only when you switch them on: CALL_BRAIN=llm in .env.

    "auto" from the web page means the FREE keyword brain unless CALL_BRAIN=llm, so opening the
    demo never spends money by surprise (a key being present is not the same as permission).
    Simulated dispatchers stay scripted (free) either way.
    """
    if requested in ("keyword", "llm"):
        return requested if requested == "keyword" or config.get("CALL_BRAIN") == "llm" else "keyword"
    return "llm" if config.get("CALL_BRAIN") == "llm" else "keyword"


def new_session(task: FollowUpTask, load_summary: str, mode: str, brain: str):
    """Factory for a live call. Tests replace this function with a fake."""
    from app.calls.session import CallSession

    return CallSession(task, load_summary, brain=pick_brain(brain), mode=mode)


def run_simulation(task: FollowUpTask, load_summary: str, persona: str, brain: str) -> CallRecord:
    from app.calls.session import simulate_call

    return simulate_call(task, load_summary, persona, brain=pick_brain(brain))


def personas() -> dict[str, str]:
    from app.calls.session import PERSONAS

    return PERSONAS


@dataclass
class LiveCall:
    session: Any
    load_id: str
    task_id: str


LIVE: dict[str, LiveCall] = {}  # call id -> the running session (in memory only)


def _norm(s: str) -> str:
    return " ".join(s.lower().split())


def quote_is_real(record: CallRecord, c: Confirmation) -> bool:
    """Double check of B's rule: the quote must be in the party turn it points to.
    One exception: NO_ANSWER quotes the system's "[no answer]" turn, because nobody spoke."""
    if not 0 <= c.turn_index < len(record.turns):
        return False
    turn = record.turns[c.turn_index]
    speaker_ok = turn.speaker == "party" or (turn.speaker == "system" and c.type == ConfirmationType.NO_ANSWER)
    return speaker_ok and bool(_norm(c.quote)) and _norm(c.quote) in _norm(turn.text)


def _save_call(state: LoadState, record: CallRecord) -> None:
    state.calls = [c for c in state.calls if c.id != record.id] + [record.model_copy(deep=True)]


def _apply_all(state: LoadState, task: FollowUpTask, record: CallRecord, confirmations: list[Confirmation]) -> None:
    for c in confirmations:
        if quote_is_real(record, c):
            apply_confirmation(state, task, c)
        else:
            state.log("system", "confirmation_rejected", task_id=task.id, type=str(c.type),
                      reason="quote not found in the party's words", quote=c.quote)


def _finish(state: LoadState, task: FollowUpTask, record: CallRecord) -> None:
    if task.status == TaskStatus.CALLING:  # the call ended without any outcome
        task.status = TaskStatus.RETRY
    outcome = str(record.outcome) if record.outcome else None
    state.log("agent", "call_ended", call_id=record.id, task_id=task.id, outcome=outcome)


def start_call(store: Store, task_id: str, mode: str = "text", brain: str = "auto") -> tuple[CallRecord, str]:
    found = store.find_task(task_id)
    if found is None:
        raise KeyError(task_id)
    state, task = found
    session = new_session(task.model_copy(deep=True), load_summary_text(state), mode, brain)
    agent_text = session.start()
    record = session.record
    LIVE[record.id] = LiveCall(session=session, load_id=state.load_id, task_id=task.id)
    task.status = TaskStatus.CALLING
    _save_call(state, record)
    state.log("agent", "call_started", call_id=record.id, task_id=task.id, mode=mode, brain=record.brain)
    store.save(state)
    return record, agent_text


def _live(store: Store, call_id: str) -> tuple[LiveCall, LoadState, FollowUpTask]:
    live = LIVE.get(call_id)
    if live is None:
        raise KeyError(call_id)
    state = store.get(live.load_id)
    return live, state, state.task(live.task_id)


def call_turn(store: Store, call_id: str, text: str) -> dict:
    live, state, task = _live(store, call_id)
    result = live.session.turn(text)
    record = live.session.record
    _save_call(state, record)
    _apply_all(state, task, record, list(result.confirmations))
    if result.done:
        _finish(state, task, record)
        LIVE.pop(call_id, None)
    store.save(state)
    return {"agent_text": result.agent_text, "done": result.done,
            "confirmations": [c.model_dump(mode="json") for c in result.confirmations],
            "call": record.model_dump(mode="json"), "load": detail(state)}


def _ended_call(store: Store, call_id: str) -> dict:
    """The agent already hung up (done=True on the last turn): just return what we have."""
    for state in store.all():
        record = next((c for c in state.calls if c.id == call_id), None)
        if record:
            return {"call": record.model_dump(mode="json"), "load": detail(state)}
    raise KeyError(call_id)


def end_call(store: Store, call_id: str) -> dict:
    if call_id not in LIVE:
        return _ended_call(store, call_id)
    live, state, task = _live(store, call_id)
    record = live.session.end()
    _save_call(state, record)
    _finish(state, task, record)
    LIVE.pop(call_id, None)
    store.save(state)
    return {"call": record.model_dump(mode="json"), "load": detail(state)}


def simulate(store: Store, task_id: str, persona: str, brain: str = "auto") -> dict:
    found = store.find_task(task_id)
    if found is None:
        raise KeyError(task_id)
    state, task = found
    record = run_simulation(task.model_copy(deep=True), load_summary_text(state), persona, brain)
    state.log("agent", "call_started", call_id=record.id, task_id=task.id, mode=record.mode, brain=record.brain)
    task.status = TaskStatus.CALLING
    _save_call(state, record)
    _apply_all(state, task, record, list(record.confirmations))
    _finish(state, task, record)
    store.save(state)
    return {"call": record.model_dump(mode="json"), "load": detail(state)}
