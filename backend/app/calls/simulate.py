"""Pretend dispatchers, so the call agent can be tested without calling a real carrier.

    ScriptedDispatcher  fixed lines in order, whatever the agent says. Free, repeatable, but it can't
                        react. The lines fit LD-1042 (detention $350 claimed, $300 allowed) and a
                        POD-missing load. SYNTHETIC: every line was written by us, not taken from a real call.
    LLMDispatcher       an LLM plays the persona and reacts like a person. PAID: only when asked.

Both end their side of the call by returning None.

    persona ──▶ dispatcher.reply(agent_text) ──▶ party text ──▶ CallSession.turn() ──▶ agent text ─┐
        ▲                                                                                        │
        └────────────────────────────────────────────────────────────────────────────────────────┘

"no_answer" has no lines at all: nobody picks up. The session records that as a SYSTEM outcome
(see CallSession.no_answer), never as words put into the dispatcher's mouth.
"""

from __future__ import annotations

from app.calls.case import DETENTION_CODES, POD_CODES
from app.extraction.clients import LLMClient
from app.followup.models import FollowUpTask

PERSONAS: dict[str, str] = {
    "cooperative": "Helpful dispatcher: agrees to the allowed amount, or promises the POD by tonight.",
    "busy_callback": "Driving / busy: asks to be called back in an hour.",
    "disputes": "Disagrees: says the driver was there 7 hours (detention), or that the POD was already sent.",
    "wrong_person": "Not the right contact: points to Dana Ruiz in billing, 555-010-9000.",
    "no_answer": "Nobody picks up the phone.",
    "haggles": "Asks for $325 first (above the rate con), then accepts $300.",
    "angry": "Upset about the call and asks for a real person.",
}

# persona -> kind of task -> lines in order. kind: "detention" | "pod" | "times" | "lumper" | "damage" | "other"
SCRIPTS: dict[str, dict[str, list[str]]] = {
    "cooperative": {
        "detention": ["Yeah, $300 is fine. Go ahead with that."],
        "pod": ["Oh sure, I'll email the signed POD to you by tonight."],
        "times": ["Sure. The driver got in at 8:00 and left at 14:00, J. Alvarez signed."],
        "lumper": ["You're right, the actual lumper charge was $240. Please correct it to $240."],
        "damage": ["Yes, two cartons were crushed. The receiver accepted the rest and the driver took photos."],
        "other": ["Sure, what do you need from me?"],
    },
    "busy_callback": {"any": ["I'm driving right now, can you call me back in an hour?"]},
    "disputes": {
        "detention": ["No, that's not right, my driver was there 7 hours. I'll send you the gate log."],
        "pod": ["We already sent the POD to your billing email on Monday."],
        "lumper": ["That's what the warehouse charged us. I'll send you the lumper receipt today."],
        "damage": ["Those 2 cartons were damaged at loading, not by us. The receiver accepted them anyway."],
        "other": ["No, that's wrong, I don't agree with that."],
    },
    "wrong_person": {"any": [
        "This isn't Chris. You need to talk to Dana Ruiz in billing, her number is 555-010-9000."]},
    "no_answer": {"any": []},
    "haggles": {
        "detention": ["Okay, I'll accept $325. We had a long wait.", "Fine, $300 works."],
        "pod": ["Hmm, I guess I can send it, maybe tomorrow.", "Yes, tomorrow."],
        "other": ["Let me think about it."],
    },
    "angry": {"any": ["This is ridiculous, stop calling me about this. I want to talk to a real person."]},
}


def task_kind(task: FollowUpTask) -> str:
    code = task.exception_code
    if code in POD_CODES:
        return "pod"
    if code == "DETENTION_NO_EVIDENCE":
        return "times"
    if code in DETENTION_CODES:
        return "detention"
    if code.startswith("LUMPER_"):
        return "lumper"
    if code == "OSD_NOTED":
        return "damage"
    return "other"


def script_for(persona: str, task: FollowUpTask) -> list[str]:
    if persona not in SCRIPTS:
        raise ValueError(f"unknown persona {persona!r}; choose one of {sorted(PERSONAS)}")
    lines = SCRIPTS[persona]
    kind = task_kind(task)
    if "any" in lines:
        return list(lines["any"])
    if kind in lines:
        return list(lines[kind])
    if kind == "times" and "other" not in lines:  # older scripts used "other" for times
        return []
    return list(lines.get("other", []))


class ScriptedDispatcher:
    simulated = True

    def __init__(self, lines: list[str]):
        self.lines = list(lines)

    @property
    def picks_up(self) -> bool:
        return bool(self.lines)

    def reply(self, agent_text: str) -> str | None:
        return self.lines.pop(0) if self.lines else None


class LLMDispatcher:
    """An LLM plays the carrier's dispatcher. PAID: every reply is one model call."""

    simulated = False
    PROMPT = """You are {name}, a dispatcher at {carrier}, a US trucking company, answering a phone call
about load {load}. Your situation: {persona}
Speak like a busy dispatcher: 1 or 2 short sentences, casual US English. Answer what you are asked; don't
volunteer everything at once. Never say you are an AI. When the caller says goodbye, reply exactly: [END]"""

    def __init__(self, llm: LLMClient, persona: str, task: FollowUpTask, max_turns: int = 8):
        if persona not in PERSONAS:
            raise ValueError(f"unknown persona {persona!r}")
        self.llm, self.max_turns, self.turns = llm, max_turns, 0
        name = task.contact.name if task.contact and task.contact.name else "the dispatcher"
        carrier = (task.contact.company if task.contact else None) or task.facts.get("carrier", "the carrier")
        self.system = self.PROMPT.format(name=name, carrier=carrier, load=task.load_id, persona=PERSONAS[persona])
        self.history: list[dict] = []  # from the dispatcher's side: the agent is "user"
        self.picks_up = persona != "no_answer"
        self.cost_usd = 0.0

    def reply(self, agent_text: str) -> str | None:
        self.turns += 1
        if not self.picks_up or self.turns > self.max_turns:
            return None
        self.history.append({"role": "user", "content": agent_text})
        r = self.llm.chat([{"role": "system", "content": self.system}, *self.history], max_tokens=120)
        self.cost_usd += r.cost_usd
        text = r.content.strip()
        self.history.append({"role": "assistant", "content": text})
        return None if not text or "[END]" in text else text
