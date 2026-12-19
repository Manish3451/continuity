"""The freight follow-up CASE: who is calling, why, how the call goes, and the hard rules.

Ported from Earshot's rescue/cases.py, simplified: one case, tuned per exception code.

    ┌────────────────────────────────────────────────────────────────┐
    │ who: "an automated billing assistant for <broker>"             │  same on every call
    │ style: US English, 1-2 short sentences, confirm numbers back   │  (disclosed in the
    │ hard rules: never above the rate con, never promise payment…   │   opening line)
    ├────────────────────────────────────────────────────────────────┤
    │ purpose + playbook for THIS exception (POD_MISSING, …)         │  one per exception code
    ├────────────────────────────────────────────────────────────────┤
    │ the facts the agent may cite (task.facts) and the ask          │  one per task
    └────────────────────────────────────────────────────────────────┘

The opening line is written by CODE, not by the model: the compliance disclosure ("automated assistant")
is then said on every call, word for word, whichever brain runs.
"""

from __future__ import annotations

import json

from app.followup.models import FollowUpTask
from app.samples import BROKER

POD_CODES = {"POD_MISSING", "POD_UNSIGNED"}
DETENTION_CODES = {"DETENTION_OVERCLAIMED", "DETENTION_NO_EVIDENCE"}

PURPOSE = {
    "POD_MISSING": "get the signed proof of delivery (POD) for this load, and when it will be sent",
    "POD_UNSIGNED": "get a POD signed by the receiver for this load, and when it will be sent",
    "DETENTION_OVERCLAIMED": "settle the detention amount: the rate con allows less than the carrier invoiced",
    "DETENTION_NO_EVIDENCE": "get the in/out times at the receiver (and who signed) to support the detention claim",
    "LUMPER_OVER_CAP": "check the lumper amount, which is above the rate con cap, or get the receipt",
    "LUMPER_DUPLICATE": "check a lumper charge that looks billed twice",
    "OSD_NOTED": "get the details of the damage noted on the POD (pieces, accepted or refused, photos)",
}

PLAYBOOK = {
    "POD_MISSING": [
        "Ask if they can send the signed POD.",
        "If yes, ask by when (and to which email if they say), confirm it back, record POD_WILL_SEND.",
        "If they say it was already sent, record POD_SENT (to where, if said).",
        "If they cannot get it, record POD_UNAVAILABLE with their reason.",
    ],
    "DETENTION_OVERCLAIMED": [
        "Explain the numbers from the facts: claimed, hours at receiver, free hours, rate, allowed.",
        "Ask them to accept the allowed amount.",
        "Clear yes → confirm the amount back, record DETENTION_ACCEPTED with that amount.",
        "They ask for MORE than allowed → say you can only confirm the allowed amount on this call; "
        "ask again, or ask for proof of the extra time.",
        "They disagree → record DETENTION_DISPUTED (hours they claim, whether they will send proof).",
    ],
    "DETENTION_NO_EVIDENCE": [
        "Ask for the arrival and departure times at the receiver and who signed.",
        "Times given → confirm them back, record TIMES_CONFIRMED.",
        "They will send signed times → record WILL_SEND_SIGNED_TIMES with when.",
    ],
    "LUMPER_OVER_CAP": [
        "Say the lumper amount and the rate con cap.",
        "Corrected amount → record AMOUNT_CORRECTED; they will send the receipt → record RECEIPT_WILL_SEND.",
    ],
    "LUMPER_DUPLICATE": ["Ask whether the lumper was paid once; a corrected amount → AMOUNT_CORRECTED."],
    "OSD_NOTED": [
        "Ask how many pieces were damaged, whether the receiver accepted or refused them, and if there are photos.",
        "Record DAMAGE_DETAILS. Never agree to a claim or deduction: a person decides.",
    ],
}
PLAYBOOK["POD_UNSIGNED"] = PLAYBOOK["POD_MISSING"]

STYLE = """You are SPEAKING on a phone call in US English: 1 or 2 short sentences per reply, no lists,
no markdown. Say numbers clearly ("three hundred dollars") and repeat any number or date back before you
record it. Be polite and brief: dispatchers are busy."""

HARD_RULES = """HARD RULES (code also checks them; a tool returns ok=false with an error if you break one):
- Only cite numbers from FACTS. Never invent amounts, dates, names or policies.
- Never agree to an amount above what the rate con allows ({allowed}). Money above the rate con goes to a person.
- Never promise a payment date or say when the carrier will be paid.
- Record a confirmation ONLY when the person clearly said it. The quote must be their exact words from one
  of their turns. A "maybe" or "I'll check" is not a confirmation.
- Allowed confirmation types on this call: {allowed_types}.
- Escalate (escalate tool) if they are angry, dispute something beyond this load's question, or stay confused.
- They are busy → schedule_callback with when they said. Wrong person → record WRONG_CONTACT with the
  correct name/phone if they gave it.
- Call record_confirmation FIRST and speak after it returns ok=true. Then say a short goodbye and call end_call."""


def broker_name(task: FollowUpTask) -> str:
    return str(task.facts.get("broker") or BROKER)


def allowed_amount(task: FollowUpTask) -> float | None:
    """The most the rate con allows for detention on this load (None if the task has no such fact)."""
    value = task.facts.get("allowed")
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def money(x: float) -> str:
    """300.0 -> "$300", 312.5 -> "$312.50"."""
    return f"${x:,.0f}" if float(x).is_integer() else f"${x:,.2f}"


def ask_line(task: FollowUpTask) -> str:
    """The question, in one or two spoken sentences, built only from task.facts."""
    f = task.facts
    if task.exception_code == "DETENTION_OVERCLAIMED" and allowed_amount(task) is not None:
        allowed = allowed_amount(task)
        parts = [f"Your detention invoice says {money(f['claimed'])}" if "claimed" in f else "About your detention"]
        if {"hours_at_receiver", "free_hours", "rate"} <= f.keys():
            billable = float(f["hours_at_receiver"]) - float(f["free_hours"])
            parts.append(f"but the POD shows {float(f['hours_at_receiver']):g} hours at the receiver, "
                         f"which is {billable:g} billable hours at {money(float(f['rate']))}, so {money(allowed)}")
        else:
            parts.append(f"but the rate con allows {money(allowed)}")
        return ", ".join(parts) + f". Can you confirm {money(allowed)}?"
    if task.exception_code in POD_CODES:
        return "We don't have a signed proof of delivery yet. Can you send it over, and by when?"
    if task.exception_code == "DETENTION_NO_EVIDENCE":
        return "Can you give me the driver's in and out times at the receiver, and who signed?"
    if task.exception_code == "OSD_NOTED":
        return "The POD notes damage. How many pieces, and did the receiver accept them?"
    return task.ask


def opening_line(task: FollowUpTask) -> str:
    """Disclose: automated assistant, for whom, which load. Then the ask."""
    name = task.contact.name.split()[0] if task.contact and task.contact.name else None
    hello = f"Hi {name}, this is" if name else "Hi, this is"
    return (f"{hello} an automated billing assistant for {broker_name(task)}, calling about load "
            f"{task.load_id}. {ask_line(task)}")


def system_prompt(task: FollowUpTask, load_summary: str) -> str:
    """The LLM brain's instructions: who, purpose, playbook, style, facts, hard rules."""
    allowed = allowed_amount(task)
    steps = "\n".join(f"- {s}" for s in PLAYBOOK.get(task.exception_code, [task.ask]))
    contact = task.contact.model_dump(exclude_none=True) if task.contact else {}
    return "\n\n".join([
        f"You are an automated billing assistant for {broker_name(task)}, a freight broker, on a call with "
        f"the carrier about load {task.load_id}. Purpose: "
        f"{PURPOSE.get(task.exception_code, task.ask)}. You already said you are an automated assistant.",
        STYLE,
        f"LOAD: {load_summary}",
        f"CONTACT: {json.dumps(contact)}",
        f"WHAT TO ASK: {task.ask}",
        f"FACTS (the only numbers you may cite): {json.dumps(task.facts, default=str)}",
        f"PLAYBOOK:\n{steps}",
        HARD_RULES.format(allowed=money(allowed) if allowed is not None else "n/a",
                          allowed_types=", ".join(t.value for t in task.allowed)),
    ])
