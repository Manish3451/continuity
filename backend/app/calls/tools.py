"""The tools the call agent may use, and the guards that make a confirmation trustworthy.

    brain wants: record_confirmation(type, value, quote)
                    │
                    ▼
    ┌───────────────────────────────────────────────┐
    │ 1. type in task.allowed?                      │── no ──▶ {"ok": False, "error": "..."}
    │ 2. quote really said by the party? (which turn)│── no ──▶ {"ok": False, "error": "..."}
    │ 3. value OK? (detention ≤ rate con allows,     │── no ──▶ {"ok": False, "error": "..."}
    │    and the amount was said or proposed)        │
    └───────────────────────────────────────────────┘
                    │ yes
                    ▼
    Confirmation added to the CallRecord       ──▶ {"ok": True, "confirmation": {...}}

Tools NEVER raise at the agent: every problem comes back as {"ok": False, "error": ...} written so the
model can act on it (like Earshot's rescue/toolbox.py). No proof, no update.
"""

from __future__ import annotations

import re
from typing import Any

from app.calls.case import allowed_amount, money
from app.followup.models import CallRecord, Confirmation, ConfirmationType, FollowUpTask

CENT = 0.01

TOOL_SPECS: list[dict[str, Any]] = [
    {"type": "function", "function": {
        "name": "record_confirmation",
        "description": "Record what the person clearly confirmed. quote = their exact words from one of their turns.",
        "parameters": {"type": "object", "properties": {
            "type": {"type": "string", "description": "a confirmation type allowed on this call"},
            "value": {"type": "object", "description": "e.g. {\"amount\": 300} or {\"by\": \"tonight\"}"},
            "quote": {"type": "string", "description": "the person's exact words"},
        }, "required": ["type", "quote"]},
    }},
    {"type": "function", "function": {
        "name": "schedule_callback",
        "description": "The person asked to be called back. when = as they said it.",
        "parameters": {"type": "object", "properties": {
            "when": {"type": "string"}, "quote": {"type": "string", "description": "their exact words"},
        }, "required": ["when", "quote"]},
    }},
    {"type": "function", "function": {
        "name": "escalate",
        "description": "Hand over to a person: anger, a dispute beyond this question, or confusion.",
        "parameters": {"type": "object", "properties": {"reason": {"type": "string"}}, "required": ["reason"]},
    }},
    {"type": "function", "function": {
        "name": "end_call",
        "description": "Hang up, after a short goodbye.",
        "parameters": {"type": "object", "properties": {}},
    }},
]


def normalize(text: str) -> str:
    """Lower case, one space between words: the quote check ignores case and spacing."""
    return " ".join(text.lower().split())


def _clean_quote(quote: str) -> str:
    return quote.strip().strip("\"'“”‘’").strip()


_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def last_sentence(text: str) -> str:
    parts = [p for p in re.split(r"(?<=[.!?])\s+", text.strip()) if p]
    return parts[-1] if parts else ""


def _numbers(text: str) -> list[float]:
    return [float(n.replace(",", "")) for n in _NUMBER.findall(text)]


class CallTools:
    """The agent's tools for ONE call. Writes go into `record`; `ended` says end_call was called."""

    def __init__(self, task: FollowUpTask, record: CallRecord):
        self.task, self.record = task, record
        self.ended = False

    # ---- dispatcher ---------------------------------------------------------------

    def run(self, name: str, args: dict[str, Any] | None) -> dict[str, Any]:
        """Run one tool by name. Never raises."""
        args = args if isinstance(args, dict) else {}
        try:
            if name == "record_confirmation":
                return self.record_confirmation(args.get("type", ""), args.get("value"), args.get("quote", ""))
            if name == "schedule_callback":
                return self.schedule_callback(args.get("when", ""), args.get("quote", ""))
            if name == "escalate":
                return self.escalate(args.get("reason", ""))
            if name == "end_call":
                return self.end_call()
            names = [t["function"]["name"] for t in TOOL_SPECS]
            return {"ok": False, "error": f"unknown tool {name!r}; use one of {names}"}
        except Exception as e:  # a guard bug must not crash the call
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    # ---- the tools ------------------------------------------------------------------

    def record_confirmation(self, type_: str, value: Any, quote: str) -> dict[str, Any]:
        allowed = [t.value for t in self.task.allowed]
        if type_ not in allowed:
            return {"ok": False, "error": f"type {type_!r} is not allowed on this call; allowed: {allowed}"}
        ctype = ConfirmationType(type_)
        if ctype == ConfirmationType.NO_ANSWER:
            return {"ok": False, "error": "NO_ANSWER is recorded by the system when nobody picks up, not by you"}
        value = dict(value) if isinstance(value, dict) else {}
        quote = _clean_quote(str(quote or ""))
        turn_index = self.find_quote(quote)
        if turn_index is None:
            return {"ok": False, "error": "that quote is not in anything the person said; use their exact words "
                                          "from one of their turns, or ask them to confirm"}
        problem = self._check_value(ctype, value, quote, turn_index)
        if problem:
            return {"ok": False, "error": problem}
        for c in self.record.confirmations:  # same thing twice: keep one
            if c.type == ctype and c.value == value:
                return {"ok": True, "confirmation": c.model_dump(mode="json"), "note": "already recorded"}
        c = Confirmation(type=ctype, value=value, quote=quote, turn_index=turn_index, call_id=self.record.id,
                         by=self.task.contact.name if self.task.contact else None)
        self.record.confirmations.append(c)
        return {"ok": True, "confirmation": c.model_dump(mode="json")}

    def schedule_callback(self, when: str, quote: str) -> dict[str, Any]:
        when = str(when or "").strip() or "later"
        return self.record_confirmation(ConfirmationType.CALLBACK.value, {"when": when}, quote)

    def escalate(self, reason: str) -> dict[str, Any]:
        """Hand over to a person. The quote is the person's latest turn, word for word (what we escalated on)."""
        reason = str(reason or "").strip() or "agent asked for a person"
        last = self.last_party_turn()
        if last is None:
            return {"ok": False, "error": "nobody has spoken yet; there is nothing to escalate"}
        return self.record_confirmation(ConfirmationType.ESCALATE.value, {"reason": reason},
                                        self.record.turns[last].text)

    def end_call(self) -> dict[str, Any]:
        self.ended = True
        return {"ok": True}

    # ---- guards -----------------------------------------------------------------------

    def find_quote(self, quote: str) -> int | None:
        """Index (into record.turns) of the latest PARTY turn that contains the quote, else None."""
        q = normalize(quote)
        if len(q) < 2:
            return None
        for i in range(len(self.record.turns) - 1, -1, -1):
            turn = self.record.turns[i]
            if turn.speaker == "party" and q in normalize(turn.text):
                return i
        return None

    def last_party_turn(self) -> int | None:
        for i in range(len(self.record.turns) - 1, -1, -1):
            if self.record.turns[i].speaker == "party":
                return i
        return None

    def _check_value(self, ctype: ConfirmationType, value: dict, quote: str, turn_index: int) -> str | None:
        if ctype not in (ConfirmationType.DETENTION_ACCEPTED, ConfirmationType.AMOUNT_CORRECTED):
            return None
        try:
            amount = float(value.get("amount"))
        except (TypeError, ValueError):
            return "value.amount must be a number, e.g. {\"amount\": 300}"
        value["amount"] = amount
        if ctype == ConfirmationType.DETENTION_ACCEPTED:
            limit = allowed_amount(self.task)
            if limit is None:
                return "this task has no allowed detention amount; escalate instead"
            if amount > limit + CENT:
                return (f"amount {money(amount)} is above the {money(limit)} the rate con allows; you must not agree "
                        f"to it. Say you can only confirm {money(limit)} on this call, or ask for proof of the "
                        "extra time (money above the rate con goes to a person)")
        # The person must have said the number, or said yes right after the agent proposed it.
        said = _numbers(quote)
        before = self.record.turns[turn_index - 1] if turn_index > 0 else None
        # only the agent's LAST sentence counts as a proposal ("Can you confirm $300?"), not every number it said
        proposed = _numbers(last_sentence(before.text)) if before is not None and before.speaker == "agent" else []
        if not any(abs(n - amount) < CENT for n in said + proposed):
            return (f"the person did not say {money(amount)} and you did not propose it just before their yes; "
                    "ask them to confirm the exact amount")
        return None
