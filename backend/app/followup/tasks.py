"""Step C1: each BLOCK exception that a phone call can fix becomes a follow-up task.

    LoadResult.exceptions ──▶ keep BLOCK + code in ALLOWED ──▶ FollowUpTask
                                                                ├─ contact  (rate con dispatcher)
                                                                ├─ facts    (evidence numbers + load id + carrier)
                                                                ├─ ask      (plain English: what to ask)
                                                                └─ allowed  (ALLOWED[code] + ALWAYS_ALLOWED)

Example (LD-1042):
    DETENTION_OVERCLAIMED, evidence {claimed: 350, allowed: 300, ...}
      ──▶ task "LD-1042:DETENTION_OVERCLAIMED", call Chris Malone at Prairie Line,
          ask "... Ask them to accept $300.00 or send proof of the extra time."

Task ids are stable (f"{load_id}:{code}"), so running the rules again never duplicates a task.
"""

from __future__ import annotations

from typing import Any

from app.followup.models import ALLOWED, ALWAYS_ALLOWED, Contact, FollowUpTask
from app.models import LoadBundle, LoadException, LoadResult, Severity


def task_id(load_id: str, code: str) -> str:
    return f"{load_id}:{code}"


def contact_for(bundle: LoadBundle) -> Contact | None:
    """Who to call: the carrier's dispatcher, as written on the rate confirmation."""
    rc = bundle.rate_con
    if rc is None:
        return None
    return Contact(name=rc.dispatcher_name, role="dispatcher", company=rc.carrier_name,
                   phone=rc.dispatcher_phone, email=rc.dispatcher_email)


def facts_for(exc: LoadException, bundle: LoadBundle) -> dict[str, Any]:
    """The numbers the agent may say out loud. Nothing else: the agent must not invent figures."""
    facts: dict[str, Any] = {"load_id": bundle.load_id}
    if bundle.rate_con:
        facts["carrier"] = bundle.rate_con.carrier_name
    facts.update({k: v for k, v in exc.evidence.items() if v is not None})
    return facts


def _money(x: Any) -> str:
    return f"${float(x):,.2f}"


def ask_for(exc: LoadException, facts: dict[str, Any]) -> str:
    """What to ask, in plain English, built only from the facts."""
    code, load = exc.code, facts["load_id"]
    if code == "POD_MISSING":
        return f"Ask them to send the signed proof of delivery (POD) for {load}, and by when."
    if code == "POD_UNSIGNED":
        return f"The POD for {load} has no receiver signature. Ask them to send the signed copy, and by when."
    if code == "DETENTION_OVERCLAIMED":
        return (f"Their detention invoice says {_money(facts['claimed'])}, but the rate con allows "
                f"{_money(facts['allowed'])} ({facts['hours_at_receiver']:g} h at the receiver minus "
                f"{facts['free_hours']:g} h free, at {_money(facts['rate'])}/h). "
                f"Ask them to accept {_money(facts['allowed'])} or send proof of the extra time.")
    if code == "DETENTION_NO_EVIDENCE":
        return (f"They claim {_money(facts['claimed'])} detention, but the POD has no in/out times. "
                "Ask for the arrival and departure times and who signed, or a POD with signed times.")
    if code == "LUMPER_OVER_CAP":
        return (f"The lumper receipt is {_money(facts['amount'])}, the rate con caps it at {_money(facts['cap'])}. "
                "Ask them to confirm the correct amount or send the receipt.")
    if code == "LUMPER_DUPLICATE":
        return (f"We have two lumper receipts for {_money(facts['amount'])} on {facts['date']}. "
                "Ask which amount is correct.")
    if code == "OSD_NOTED":
        notes = facts.get("osd_notes") or "a piece count difference"
        return (f"The POD notes '{notes}'. Ask how many pieces were affected, whether the receiver "
                "accepted or refused them, and whether there are photos.")
    return exc.follow_up or exc.message


def tasks_for(result: LoadResult, bundle: LoadBundle) -> list[FollowUpTask]:
    """One task per BLOCK exception that has an ALLOWED entry."""
    tasks = []
    contact = contact_for(bundle)
    for exc in result.exceptions:
        if exc.severity != Severity.BLOCK or exc.code not in ALLOWED:
            continue
        facts = facts_for(exc, bundle)
        tasks.append(FollowUpTask(
            id=task_id(result.load_id, exc.code),
            load_id=result.load_id,
            exception_code=exc.code,
            contact=contact.model_copy() if contact else None,
            ask=ask_for(exc, facts),
            facts=facts,
            allowed=list(ALLOWED[exc.code]) + list(ALWAYS_ALLOWED),
        ))
    return tasks


def merge_tasks(existing: list[FollowUpTask], fresh: list[FollowUpTask]) -> list[FollowUpTask]:
    """Keep every existing task (with its status and history); add only tasks that are new."""
    have = {t.id for t in existing}
    return existing + [t for t in fresh if t.id not in have]
