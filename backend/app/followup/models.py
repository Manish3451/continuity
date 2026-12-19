"""SHARED CONTRACT for chase & confirm. The backend, the call agent and the API all use these.

    LoadException ──tasks.py──▶ FollowUpTask ──CallSession──▶ CallRecord + Confirmation(s)
                                      ▲                                │
                                      └──────── resolve.py ◀───────────┘
                                      (confirmation updates the load, re-runs the rules)

Rule everywhere: a Confirmation must carry the other party's EXACT words (quote), and that
quote must appear in one of their turns in the call. No proof, no update.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


def now() -> datetime:
    return datetime.now().replace(microsecond=0)


class ConfirmationType(StrEnum):
    POD_WILL_SEND = "POD_WILL_SEND"  # value: {"by": "<when, as said>", "to": "<email/portal, if said>"}
    POD_SENT = "POD_SENT"  # value: {"to": "..."}
    POD_UNAVAILABLE = "POD_UNAVAILABLE"  # value: {"reason": "..."}
    DETENTION_ACCEPTED = "DETENTION_ACCEPTED"  # value: {"amount": 300.0}
    DETENTION_DISPUTED = "DETENTION_DISPUTED"  # value: {"claimed_hours": 7, "will_send_proof": true, "reason": "..."}
    TIMES_CONFIRMED = "TIMES_CONFIRMED"  # value: {"arrived": "08:00", "departed": "14:00", "signed_by": "..."}
    WILL_SEND_SIGNED_TIMES = "WILL_SEND_SIGNED_TIMES"  # value: {"by": "..."}
    RECEIPT_WILL_SEND = "RECEIPT_WILL_SEND"  # value: {"by": "..."}
    AMOUNT_CORRECTED = "AMOUNT_CORRECTED"  # value: {"amount": 180.0}
    DAMAGE_DETAILS = "DAMAGE_DETAILS"  # value: {"pieces": 2, "accepted": true, "photos": true, "notes": "..."}
    NO_ANSWER = "NO_ANSWER"  # value: {}
    CALLBACK = "CALLBACK"  # value: {"when": "..."}
    WRONG_CONTACT = "WRONG_CONTACT"  # value: {"correct_name": "...", "correct_phone": "..."}
    ESCALATE = "ESCALATE"  # value: {"reason": "..."}


# Which confirmations may close which exception. The agent may only record types listed here.
ALLOWED: dict[str, list[ConfirmationType]] = {
    "POD_MISSING": [ConfirmationType.POD_WILL_SEND, ConfirmationType.POD_SENT, ConfirmationType.POD_UNAVAILABLE],
    "POD_UNSIGNED": [ConfirmationType.POD_WILL_SEND, ConfirmationType.POD_SENT, ConfirmationType.POD_UNAVAILABLE],
    "DETENTION_OVERCLAIMED": [ConfirmationType.DETENTION_ACCEPTED, ConfirmationType.DETENTION_DISPUTED],
    "DETENTION_NO_EVIDENCE": [ConfirmationType.TIMES_CONFIRMED, ConfirmationType.WILL_SEND_SIGNED_TIMES],
    "LUMPER_OVER_CAP": [ConfirmationType.AMOUNT_CORRECTED, ConfirmationType.RECEIPT_WILL_SEND],
    "LUMPER_DUPLICATE": [ConfirmationType.AMOUNT_CORRECTED],
    "OSD_NOTED": [ConfirmationType.DAMAGE_DETAILS],
}
# Always allowed on any call, whatever the exception.
ALWAYS_ALLOWED = [ConfirmationType.NO_ANSWER, ConfirmationType.CALLBACK, ConfirmationType.WRONG_CONTACT,
                  ConfirmationType.ESCALATE]


class Contact(BaseModel):
    name: str | None = None
    role: str = "dispatcher"  # dispatcher | driver | receiver | billing
    company: str | None = None
    phone: str | None = None
    email: str | None = None


class TaskStatus(StrEnum):
    OPEN = "open"  # nobody has called yet
    CALLING = "calling"  # a call is in progress
    WAITING_DOCUMENT = "waiting_document"  # they promised a document; re-check when it arrives / by the deadline
    NEEDS_HUMAN = "needs_human"  # disputed, damage, escalated: a person decides
    RESOLVED = "resolved"  # exception closed by a confirmation or by a person
    RETRY = "retry"  # no answer / callback: call again later


class Confirmation(BaseModel):
    type: ConfirmationType
    value: dict[str, Any] = Field(default_factory=dict)
    quote: str  # the other party's exact words; must appear in one of their turns
    turn_index: int  # index into CallRecord.turns of the party turn holding the quote
    call_id: str
    by: str | None = None  # contact name, if known
    at: datetime = Field(default_factory=now)


class FollowUpTask(BaseModel):
    id: str
    load_id: str
    exception_code: str
    contact: Contact | None = None
    ask: str  # what to ask, plain English, e.g. "Ask them to accept $300 detention or send proof of extra time"
    facts: dict[str, Any] = Field(default_factory=dict)  # numbers the agent may cite, e.g. {"claimed": 350, ...}
    allowed: list[ConfirmationType] = Field(default_factory=list)  # ALLOWED[code] + ALWAYS_ALLOWED
    status: TaskStatus = TaskStatus.OPEN
    due: datetime | None = None
    attempts: int = 0
    confirmations: list[Confirmation] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=now)


class CallTurn(BaseModel):
    speaker: str  # "agent" | "party"
    text: str
    at: datetime = Field(default_factory=now)


class CallRecord(BaseModel):
    id: str
    task_id: str
    load_id: str
    brain: str  # "llm:<model>" | "keyword"
    mode: str = "text"  # "text" | "voice" | "simulated:<persona>"
    status: str = "active"  # "active" | "ended"
    turns: list[CallTurn] = Field(default_factory=list)
    confirmations: list[Confirmation] = Field(default_factory=list)
    outcome: ConfirmationType | None = None  # the main confirmation, for the list view
    started_at: datetime = Field(default_factory=now)
    ended_at: datetime | None = None
    cost_usd: float = 0.0


class TurnResult(BaseModel):
    agent_text: str
    done: bool  # the agent ended the call
    confirmations: list[Confirmation] = Field(default_factory=list)  # NEW confirmations from this turn


class AuditEvent(BaseModel):
    at: datetime = Field(default_factory=now)
    load_id: str
    actor: str  # "system" | "agent" | "user:<name>" | "carrier:<name>"
    action: str  # e.g. "documents_uploaded", "exception_found", "call_started", "confirmation", "resolved"
    detail: dict[str, Any] = Field(default_factory=dict)
