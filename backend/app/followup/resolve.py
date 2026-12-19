"""Step C3: confirmations (from calls) and people close exceptions, then the rules run again.

    confirmation ──▶ apply_confirmation(state, task, c)
                       ├─ DETENTION_ACCEPTED $300  ─▶ override detention = $300 ─┐
                       ├─ AMOUNT_CORRECTED $200    ─▶ override lumper = $200   ─┤ (kept only if the
                       ├─ *_WILL_SEND / POD_SENT   ─▶ task WAITING_DOCUMENT     │  rule then stops firing)
                       ├─ DISPUTED / DAMAGE / ...  ─▶ task NEEDS_HUMAN          │
                       └─ NO_ANSWER / CALLBACK     ─▶ task RETRY, attempts + 1  │
                                                                                ▼
    person ──▶ resolve_manually(state, code, user, note)            refresh(state): rebuild bundle,
    new document ──▶ (service.ingest) ─────────────────────────────▶ reconcile, update resolutions + tasks

How "resolved" works (simple on purpose):
  * state.resolutions[code] = Resolution(snapshot of the exception, who, how, note).
  * An exception is OPEN if the rules flag it and it has no resolution.
  * A person's or a call's resolution stays valid while the rules flag the SAME evidence
    (e.g. OSD_NOTED "2 cartons damaged" signed off by a person stays closed). If new documents
    change the evidence (a new detention invoice says $400), the resolution is dropped: reopened.
  * When an open exception stops firing on its own (a POD arrives -> POD_MISSING gone), it gets
    a "documents" resolution by "system". If it ever fires again, that resolution is dropped.
  * Money changes (detention, lumper) are stored as overrides and are tried against the rules
    first: "$300 accepted" only sticks if the rules are then happy. Above the rate con -> a human.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from app.followup.models import Confirmation, ConfirmationType, FollowUpTask, TaskStatus, now
from app.followup.tasks import merge_tasks, tasks_for
from app.models import POD, DetentionReceipt, LoadBundle, LoadException, LoadRecord, LumperReceipt, RateCon, Severity
from app.rules import reconcile
from app.store import LoadState, Resolution

C = ConfirmationType
KINDS = {"LoadRecord": LoadRecord, "RateCon": RateCon, "POD": POD,
         "LumperReceipt": LumperReceipt, "DetentionReceipt": DetentionReceipt}

WAIT_FOR_DOCUMENT = {C.POD_WILL_SEND, C.POD_SENT, C.RECEIPT_WILL_SEND, C.WILL_SEND_SIGNED_TIMES}
NEEDS_HUMAN = {C.DETENTION_DISPUTED, C.DAMAGE_DETAILS, C.ESCALATE, C.POD_UNAVAILABLE, C.TIMES_CONFIRMED}
RETRY = {C.NO_ANSWER, C.CALLBACK, C.WRONG_CONTACT}


# ---------- building the bundle: documents + overrides ----------


def build_bundle(state: LoadState) -> LoadBundle:
    """Put every extracted record of every document into one LoadBundle, then apply overrides."""
    b = LoadBundle(load_id=state.load_id)
    for doc in state.documents:
        for rec in doc.records:
            obj = KINDS[rec["kind"]].model_validate(rec["data"])
            if isinstance(obj, LoadRecord):
                b.record = obj
            elif isinstance(obj, RateCon):
                b.rate_con = obj
            elif isinstance(obj, POD):
                b.pod = obj
            elif isinstance(obj, LumperReceipt):
                b.lumper.append(obj)
            elif isinstance(obj, DetentionReceipt):
                b.detention.append(obj)
    _apply_overrides(state, b)
    return b


def _apply_overrides(state: LoadState, b: LoadBundle) -> None:
    """An override only applies to the documents it was agreed on. New documents -> it is dropped."""
    det = state.overrides.get("detention")
    if det and b.detention and [d.amount for d in b.detention] == det["before"]:
        b.detention = [DetentionReceipt(load_id=b.load_id, amount=det["amount"],
                                        hours_claimed=b.detention[0].hours_claimed)]
    elif det:
        state.overrides.pop("detention")
    lum = state.overrides.get("lumper")
    if lum and b.lumper and [r.amount for r in b.lumper] == lum["before"]:
        first = b.lumper[0]
        b.lumper = [LumperReceipt(load_id=b.load_id, amount=lum["amount"], date=first.date, facility=first.facility)]
    elif lum:
        state.overrides.pop("lumper")


# ---------- open / resolved ----------


def is_open(state: LoadState, exc: LoadException) -> bool:
    return exc.code not in state.resolutions


def open_exceptions(state: LoadState) -> list[LoadException]:
    return [e for e in (state.result.exceptions if state.result else []) if is_open(state, e)]


def load_status(state: LoadState) -> str:
    blocked = any(e.severity == Severity.BLOCK for e in open_exceptions(state))
    return "exceptions" if blocked else "ready_to_bill"


def _still_valid(res: Resolution, current: LoadException | None) -> bool:
    if current is None:
        return True  # the rule no longer fires: the resolution stays as history
    if res.how == "documents":
        return False  # it had gone away on its own, and now it is back
    return current.evidence == res.exception.evidence  # same facts -> same decision


# ---------- refresh: re-run the rules and bring resolutions + tasks up to date ----------


def refresh(state: LoadState) -> list[Any]:
    start = len(state.audit)
    before = {e.code: e for e in (state.result.exceptions if state.result else [])}
    was_open = {code for code in before if code not in state.resolutions}

    state.bundle = build_bundle(state)
    state.result = reconcile(state.bundle)
    now_firing = {e.code: e for e in state.result.exceptions}

    for code, res in list(state.resolutions.items()):
        if not _still_valid(res, now_firing.get(code)):
            del state.resolutions[code]
            state.log("system", "reopened", code=code, reason="the documents changed")
    for code in was_open - set(now_firing):
        state.resolutions[code] = Resolution(exception=before[code], by="system", how="documents",
                                             note="No longer flagged after the documents changed.")
        state.log("system", "resolved", code=code, how="documents")
    for code, exc in now_firing.items():
        if code not in before:
            state.log("system", "exception_found", code=code, severity=str(exc.severity), message=exc.message)

    state.tasks = merge_tasks(state.tasks, tasks_for(state.result, state.bundle))
    _sync_tasks(state, now_firing)
    return state.audit[start:]


def _sync_tasks(state: LoadState, now_firing: dict[str, LoadException]) -> None:
    for task in state.tasks:
        closed = task.exception_code in state.resolutions or task.exception_code not in now_firing
        if closed and task.status != TaskStatus.RESOLVED:
            task.status = TaskStatus.RESOLVED
        elif not closed and task.status == TaskStatus.RESOLVED:
            task.status = TaskStatus.OPEN  # reopened


# ---------- confirmations from a call ----------


def apply_confirmation(state: LoadState, task: FollowUpTask, c: Confirmation) -> list[Any]:
    """Record one confirmation on its task, change the load if it allows that, re-run the rules."""
    start = len(state.audit)
    who = f"carrier:{c.by or (task.contact.name if task.contact and task.contact.name else 'unknown')}"
    if c.type not in task.allowed:
        state.log("system", "confirmation_rejected", task_id=task.id, type=str(c.type),
                  reason="type not allowed for this task", quote=c.quote)
        return state.audit[start:]
    task.confirmations.append(c)
    state.log(who, "confirmation", task_id=task.id, call_id=c.call_id, type=str(c.type),
              value=c.value, quote=c.quote)
    if task.status != TaskStatus.RESOLVED:  # a closed task is never re-opened by a later remark
        _act_on(state, task, c, who)
    refresh(state)
    return state.audit[start:]


def _act_on(state: LoadState, task: FollowUpTask, c: Confirmation, who: str) -> None:
    if c.type in (C.DETENTION_ACCEPTED, C.AMOUNT_CORRECTED):
        _money_change(state, task, c, who)
    elif c.type in WAIT_FOR_DOCUMENT:
        task.status = TaskStatus.WAITING_DOCUMENT
        task.due = parse_due(c.value.get("by")) or task.due
    elif c.type in NEEDS_HUMAN:
        task.status = TaskStatus.NEEDS_HUMAN
    elif c.type in RETRY:
        task.status = TaskStatus.RETRY
        if c.type == C.WRONG_CONTACT:
            _update_contact(task, c.value)
        else:
            task.attempts += 1
            task.due = parse_due(c.value.get("when")) or task.due


def _money_change(state: LoadState, task: FollowUpTask, c: Confirmation, who: str) -> None:
    """Try the agreed amount against the rules. It sticks only if the exception then goes away."""
    amount = _to_float(c.value.get("amount"))
    key = "detention" if task.exception_code.startswith("DETENTION") else "lumper"
    items = state.bundle.detention if key == "detention" else state.bundle.lumper
    if amount is None or not items or not task.exception_code.startswith(("DETENTION", "LUMPER")):
        task.status = TaskStatus.NEEDS_HUMAN
        return
    old = state.overrides.get(key)
    before = old["before"] if old else [x.amount for x in items]
    state.overrides[key] = {"amount": amount, "before": before}
    trial = reconcile(build_bundle(state))
    if any(e.code == task.exception_code for e in trial.exceptions):
        _restore(state, key, old)  # above what the rate con allows: never agree, a person decides
        task.status = TaskStatus.NEEDS_HUMAN
        state.log("system", "needs_human", task_id=task.id,
                  reason=f"${amount:,.2f} is still above what the rate con allows")
        return
    exc = next(e for e in state.result.exceptions if e.code == task.exception_code)
    state.resolutions[task.exception_code] = Resolution(
        exception=exc, by=who, how="confirmation", note=f'{c.type}: ${amount:,.2f}. "{c.quote}"')
    task.status = TaskStatus.RESOLVED
    state.log(who, "resolved", code=task.exception_code, how="confirmation", amount=amount, quote=c.quote)


def _restore(state: LoadState, key: str, old: dict | None) -> None:
    if old is None:
        state.overrides.pop(key, None)
    else:
        state.overrides[key] = old


def _update_contact(task: FollowUpTask, value: dict[str, Any]) -> None:
    if task.contact is None:
        return
    if value.get("correct_name"):
        task.contact.name = str(value["correct_name"])
    if value.get("correct_phone"):
        task.contact.phone = str(value["correct_phone"])


# ---------- a person resolves an exception ----------


def resolve_manually(state: LoadState, code: str, user: str, note: str) -> list[Any]:
    """A person closes an exception with a note. Raises KeyError if the rules don't flag it."""
    exc = next((e for e in (state.result.exceptions if state.result else []) if e.code == code), None)
    if exc is None:
        raise KeyError(code)
    start = len(state.audit)
    actor = f"user:{user or 'unknown'}"
    state.resolutions[code] = Resolution(exception=exc, by=actor, how="person", note=note)
    state.log(actor, "resolved", code=code, how="person", note=note)
    refresh(state)
    return state.audit[start:]


# ---------- small helpers ----------


def _to_float(x: Any) -> float | None:
    try:
        return float(str(x).replace("$", "").replace(",", ""))
    except (TypeError, ValueError):
        return None


def parse_due(text: Any) -> datetime | None:
    """'2026-12-20T12:00', 'tomorrow', 'today', 'end of day' -> a datetime. Anything else -> None."""
    if not text:
        return None
    s = str(text).strip().lower()
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        pass
    five_pm = now().replace(hour=17, minute=0, second=0)
    if "tomorrow" in s:
        return five_pm + timedelta(days=1)
    if any(w in s for w in ("today", "tonight", "end of day", "eod", "this afternoon")):
        return five_pm
    return None
