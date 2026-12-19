"""One follow-up call: the supervisor loop around a brain (Earshot's rescue/agent.py, simplified, synchronous).

    start() ── code says the opening line (discloses "automated assistant" + the load)
       │
    turn(party_text):                      ┌──────────────────────────────────────────────┐
       party turn added ─▶ brain.think() ─▶│ tool calls? ─yes─▶ tools.run() each ─┐       │
                                           │      │ no                            │       │
                                           │      ▼                               │       │
                                           │  say the text, turn ends   results ◀─┘       │
                                           └───── back into messages (≤ MAX_STEPS) ───────┘
       end_call called, or MAX_TURNS party turns ─▶ end()  (status "ended", outcome set)

Safety rules the LOOP enforces (whatever the brain):
  - words that come with a FAILED tool call are not spoken (the model may have said "confirmed" too early);
  - end_call right after a failed tool is refused, so the agent has to deal with the error first;
  - an LLM error mid-call → a polite hand-over to a person (ESCALATE), never a crash.

No answer: nobody spoke, so there is no party quote to attach. no_answer() adds a SYSTEM turn
("[no answer: ...]") and a NO_ANSWER confirmation whose quote is that system line (by="system"). The agent
itself can never record NO_ANSWER (tools.py refuses it), and no words are ever put in the party's mouth.
"""

from __future__ import annotations

import json
import uuid

from app import config
from app.calls.brains import Brain, BrainReply, KeywordBrain, LLMBrain
from app.calls.case import opening_line, system_prompt
from app.calls.simulate import PERSONAS, LLMDispatcher, ScriptedDispatcher, script_for
from app.calls.tools import CallTools
from app.extraction.clients import ClientError, LLMClient
from app.followup.models import (
    ALWAYS_ALLOWED,
    CallRecord,
    CallTurn,
    Confirmation,
    ConfirmationType,
    FollowUpTask,
    TurnResult,
    now,
)

__all__ = ["CallSession", "PERSONAS", "simulate_call", "MAX_TURNS", "MAX_STEPS"]

MAX_STEPS = 4  # think → tools rounds per party turn; more means the brain is stuck
MAX_TURNS = 10  # party turns per call before a person takes over
NO_ANSWER_TEXT = "[no answer: nobody picked up]"
HANDOVER = "Sorry, I'm having trouble on my end. A person from our billing team will call you back. Goodbye."
# For the list view: the confirmation that says most about the call wins.
OUTCOME_ORDER = [ConfirmationType.ESCALATE, ConfirmationType.WRONG_CONTACT, ConfirmationType.CALLBACK,
                 ConfirmationType.NO_ANSWER]


def make_brain(brain: str, llm: LLMClient | None) -> Brain:
    """'auto' = LLM if a key is set (or an LLM client was given), else the free keyword brain."""
    if brain == "auto":
        brain = "llm" if (llm is not None or config.get("LLM_API_KEY")) else "keyword"
    if brain == "llm":
        return LLMBrain(llm)
    if brain == "keyword":
        return KeywordBrain()
    raise ValueError(f"brain must be 'auto', 'llm' or 'keyword', not {brain!r}")


class CallSession:
    def __init__(self, task: FollowUpTask, load_summary: str, brain: str = "auto",
                 llm: LLMClient | None = None, mode: str = "text"):
        self.task, self.load_summary = task, load_summary
        self.brain = make_brain(brain, llm)
        self.record = CallRecord(id=f"call_{uuid.uuid4().hex[:8]}", task_id=task.id, load_id=task.load_id,
                                 brain=self.brain.name, mode=mode)
        self.tools = CallTools(task, self.record)
        self.messages: list[dict] = [{"role": "system", "content": system_prompt(task, load_summary)}]
        self.step_results: list[tuple[str, dict, dict]] = []  # tool results in the CURRENT turn (KeywordBrain reads)

    # ---- what a brain can look at ------------------------------------------------

    @property
    def done(self) -> bool:
        return self.record.status == "ended"

    @property
    def last_party_text(self) -> str | None:
        i = self.tools.last_party_turn()
        return self.record.turns[i].text if i is not None else None

    @property
    def party_turns(self) -> int:
        return sum(t.speaker == "party" for t in self.record.turns)

    # ---- the call ---------------------------------------------------------------------

    def start(self) -> str:
        """The opening line, written by code: the automated-assistant disclosure is said on every call."""
        text = opening_line(self.task)
        self._say(text)
        return text

    def turn(self, party_text: str) -> TurnResult:
        """The party speaks; the agent thinks, uses tools, replies. Returns only the NEW confirmations."""
        if self.done:
            return TurnResult(agent_text="", done=True)
        before = len(self.record.confirmations)
        self.record.turns.append(CallTurn(speaker="party", text=party_text))
        self.messages.append({"role": "user", "content": party_text})
        spoken = self._think_loop()
        if not self.done and not self.tools.ended and self.party_turns >= MAX_TURNS:
            self.tools.escalate("the call ran too long without an answer")
            spoken.append("Thanks for your time. A person from our billing team will follow up. Goodbye.")
            self.tools.ended = True
        fallback = "Thank you, goodbye." if self.tools.ended else "Sorry, could you say that again?"
        text = " ".join(s for s in spoken if s) or fallback
        self._say(text)
        if self.tools.ended:
            self.end()
        return TurnResult(agent_text=text, done=self.done, confirmations=self.record.confirmations[before:])

    def end(self) -> CallRecord:
        """Hang up: status 'ended', end time, and the main outcome for the list view."""
        if not self.done:
            self.record.status = "ended"
            self.record.ended_at = now()
            self.record.outcome = self.main_outcome()
        return self.record

    def no_answer(self) -> CallRecord:
        """Nobody picked up: a SYSTEM turn + a NO_ANSWER confirmation quoting it, then end. (See module doc.)"""
        self.record.turns.append(CallTurn(speaker="system", text=NO_ANSWER_TEXT))
        self.record.confirmations.append(Confirmation(
            type=ConfirmationType.NO_ANSWER, value={}, quote=NO_ANSWER_TEXT,
            turn_index=len(self.record.turns) - 1, call_id=self.record.id, by="system"))
        return self.end()

    def main_outcome(self) -> ConfirmationType | None:
        types = [c.type for c in self.record.confirmations]
        main = [t for t in types if t not in ALWAYS_ALLOWED]
        if main:
            return main[-1]
        return next((t for t in OUTCOME_ORDER if t in types), None)

    # ---- inside one turn --------------------------------------------------------------

    def _think_loop(self) -> list[str]:
        self.step_results = []
        spoken: list[str] = []
        for _ in range(MAX_STEPS):
            try:
                reply = self.brain.think(self)
            except ClientError as e:
                self.tools.escalate(f"agent error: {e}"[:200])
                self.tools.ended = True
                return [HANDOVER]
            self.record.cost_usd += reply.cost_usd
            failed = self._run_tools(reply)
            if reply.text and not failed:
                spoken.append(reply.text)
            if not reply.tool_calls or self.tools.ended:
                return spoken
        self.tools.escalate("the agent got stuck")  # MAX_STEPS rounds of tools without finishing
        self.tools.ended = True
        return spoken + [HANDOVER]

    def _run_tools(self, reply: BrainReply) -> bool:
        """Run the reply's tool calls in order; add them to messages. Returns True if any failed."""
        calls = [{"id": c.id or f"call_{len(self.step_results) + i}", "type": "function",
                  "function": {"name": c.name, "arguments": json.dumps(c.args)}}
                 for i, c in enumerate(reply.tool_calls)]
        msg: dict = {"role": "assistant", "content": reply.text or ""}
        if calls:
            msg["tool_calls"] = calls
        self.messages.append(msg)
        failed = False
        for call, spec in zip(reply.tool_calls, calls, strict=True):
            if call.name == "end_call" and failed:
                result = {"ok": False, "error": "a tool call before end_call failed; read its error and continue"}
            else:
                result = self.tools.run(call.name, call.args)
            failed = failed or not result.get("ok")
            self.step_results.append((call.name, call.args, result))
            self.messages.append({"role": "tool", "tool_call_id": spec["id"],
                                  "content": json.dumps(result, default=str)})
        return failed

    def _say(self, text: str) -> None:
        self.record.turns.append(CallTurn(speaker="agent", text=text))
        self.messages.append({"role": "assistant", "content": text})


def simulate_call(task: FollowUpTask, load_summary: str, persona: str, brain: str = "auto",
                  llm: LLMClient | None = None, dispatcher: str = "scripted") -> CallRecord:
    """A whole call against a pretend dispatcher. dispatcher='scripted' (free, default) or 'llm' (PAID)."""
    if persona not in PERSONAS:
        raise ValueError(f"unknown persona {persona!r}; choose one of {sorted(PERSONAS)}")
    session = CallSession(task, load_summary, brain=brain, llm=llm, mode=f"simulated:{persona}")
    if dispatcher == "llm":
        party: ScriptedDispatcher | LLMDispatcher = LLMDispatcher(llm or LLMClient(), persona, task)
    else:
        party = ScriptedDispatcher(script_for(persona, task))
    if not party.picks_up:
        return session.no_answer()
    agent_text = session.start()
    while not session.done:
        said = party.reply(agent_text)
        if said is None:  # they hung up
            break
        agent_text = session.turn(said).agent_text
    record = session.end()
    record.cost_usd += getattr(party, "cost_usd", 0.0)
    return record
