"""Brains: who decides what the agent says and which tools it calls. Two, same shape.

    session ──think()──▶ ┌──────────────┐ ──▶ BrainReply(text, tool_calls, cost_usd)
                         │  LLMBrain     │  an LLM with OpenAI-style tool calling (OpenRouter). Paid.
                         │  KeywordBrain │  regex + keywords. Free, deterministic: the baseline.
                         └──────────────┘

Both return the SAME shape, so the session loop (session.py) and the tool guards (tools.py) are the
same whichever brain runs: the eval compares brains fairly (Earshot's rescue/brains.py pattern).

KeywordBrain thinks in two steps per party turn:
    step 1 (no tool results yet): read the party's words → tool calls (or a question if unclear)
    step 2 (tool results back)  : say something that matches what the tools returned
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol

from app.calls.case import POD_CODES, allowed_amount, ask_line, broker_name, money
from app.calls.tools import TOOL_SPECS
from app.extraction import clients
from app.extraction.clients import ClientError, LLMClient

if TYPE_CHECKING:
    from app.calls.session import CallSession


@dataclass
class ToolCall:
    name: str
    args: dict[str, Any]
    id: str = ""


@dataclass
class BrainReply:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    cost_usd: float = 0.0


class Brain(Protocol):
    name: str  # "llm:<model>" | "keyword"

    def think(self, session: CallSession) -> BrainReply: ...


# ---------- LLM brain ----------


def chat_with_tools(llm: LLMClient, messages: list[dict], tools: list[dict],
                    max_tokens: int = 300) -> tuple[dict, float]:
    """One OpenRouter chat call WITH tools. (LLMClient.chat has no tools parameter, so this posts the body
    itself, reusing the client's HTTP connection, its retries, and the shared cost meter with its hard cap.)
    Returns (assistant message dict, cost in USD)."""
    if not llm.api_key:
        raise ClientError("LLM_API_KEY is not set")
    clients.meter().check()
    body = {"model": llm.model, "messages": messages, "tools": tools, "tool_choice": "auto",
            "temperature": 0, "max_tokens": max_tokens, "usage": {"include": True}}
    data = clients._post(llm.http, clients.LLM_URL, body)
    try:
        message = data["choices"][0]["message"]
    except (KeyError, IndexError, TypeError) as e:
        raise ClientError(f"unexpected LLM response: {str(data)[:300]}") from e
    cost = float((data.get("usage") or {}).get("cost") or 0.0)
    clients.meter().add(cost)
    return message, cost


class LLMBrain:
    def __init__(self, llm: LLMClient | None = None):
        self.llm = llm or LLMClient()
        self.name = f"llm:{self.llm.model}"

    def think(self, session: CallSession) -> BrainReply:
        message, cost = chat_with_tools(self.llm, session.messages, TOOL_SPECS)
        calls = []
        for i, tc in enumerate(message.get("tool_calls") or []):
            fn = tc.get("function") or {}
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {"_bad_json": fn.get("arguments")}  # the tool will answer with an error the model can read
            calls.append(ToolCall(name=fn.get("name", ""), args=args, id=tc.get("id") or f"call_{i}"))
        return BrainReply(text=(message.get("content") or "").strip(), tool_calls=calls, cost_usd=cost)


# ---------- keyword brain (free baseline) ----------

ANGRY = re.compile(r"\b(ridiculous|stop calling|lawyer|sue|scam|real person|human|manager|supervisor|"
                   r"harass|unacceptable)\b", re.I)
WRONG = re.compile(r"\b(wrong (person|number)|not me|this isn'?t|you need to talk to|talk to|speak (to|with)|"
                   r"no longer works|doesn'?t work here|not the right person)\b", re.I)
CALLBACK = re.compile(r"\b(call (me )?back|busy|later|driving|in a meeting|not a good time|bad time)\b", re.I)
WHO = re.compile(r"\b(who is this|who'?s this|are you a (robot|bot|real)|is this a (robot|recording|machine))\b", re.I)
DISPUTE = re.compile(r"\b(no\b|not right|dispute|disagree|wrong|was there|won'?t accept|can'?t accept|"
                     r"not accepting|\d+(\.\d+)? (hours|hrs))", re.I)
# "Yeah, this is Chris" answers WHO is on the line; it does not agree to anything. An identity line or a greeting
# only counts as a yes when the same sentence also names an amount or uses a clear agreement word.
IDENTITY = re.compile(r"\b(this is|speaking|it'?s me|hello|hi there)\b", re.I)
STRONG_YES = re.compile(r"\b(fine|works|agree|agreed|accept|deal|sounds good|go ahead|confirm(ed)?|correct)\b", re.I)
HEDGE = re.compile(r"\b(maybe|i guess|not sure|i'?ll check|let me check|let me think|probably)\b", re.I)
PROOF = re.compile(r"\b(send|proof|log|email)\b", re.I)
ACCEPT = re.compile(r"\b(yes|yeah|yep|yup|fine|ok|okay|sounds good|agree|agreed|go ahead|that works|works|"
                    r"correct|sure|accept|deal)\b", re.I)
ALREADY_SENT = re.compile(r"\b(already (sent|emailed|faxed|uploaded)|sent it (on|yesterday|already)|we sent)\b", re.I)
UNAVAILABLE = re.compile(r"\b(don'?t have|lost|can'?t find|cannot find|unavailable|never got|no pod)\b", re.I)
WILL_SEND = re.compile(r"\b(send|email|e-mail|fax|upload)\b|\b(tonight|tomorrow|today|end of day)\b", re.I)

# "$300", "300 dollars", or a bare 3+ digit number that is not hours, a time or part of a phone number
AMOUNT = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)|(\d[\d,]*(?:\.\d+)?)\s*(?:dollars|bucks)|"
                    r"\b(\d{3,}(?:\.\d+)?)\b(?!\s*(?:hours|hrs|am|pm|[-.]\d))",
                    re.I)
HOURS = re.compile(r"(\d+(?:\.\d+)?)\s*(?:hours|hrs)\b", re.I)
PHONE = re.compile(r"\(?\d{3}\)?[-.\s]?\d{3}[-.\s]\d{4}")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
NAME = re.compile(r"(?:talk to|speak (?:to|with)|ask for|call|try|contact)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)")
WHEN = re.compile(r"(in an? (?:hour|few minutes|couple (?:of )?hours)|in \d+ (?:minutes|hours)|"
                  r"tomorrow(?: morning| afternoon)?|tonight|this afternoon|later today|end of (?:the )?day|today|"
                  r"after \d{1,2}(?::\d{2})?\s*(?:am|pm)?|by \d{1,2}(?::\d{2})?\s*(?:am|pm)|"
                  r"monday|tuesday|wednesday|thursday|friday)", re.I)
TIMES = re.compile(r"\b(\d{1,2}:\d{2}(?:\s*[ap]m)?)", re.I)


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]


def quote_for(text: str, *patterns: re.Pattern) -> str:
    """The party's words that matched: from the first to the last matching sentence (exact text, so the
    quote check passes). No sentence matches → the whole turn."""
    parts = sentences(text)
    hits = [i for i, s in enumerate(parts) if any(p.search(s) for p in patterns)]
    if not hits:
        return text.strip()
    return " ".join(parts[hits[0] : hits[-1] + 1])


def amount_in(text: str) -> float | None:
    m = AMOUNT.search(text)
    if not m:
        return None
    return float(next(g for g in m.groups() if g).replace(",", ""))


class KeywordBrain:
    name = "keyword"

    def __init__(self) -> None:
        self.unclear = 0

    def think(self, session: CallSession) -> BrainReply:
        if session.step_results:
            return self._speak_after(session)
        text = session.last_party_text or ""
        task = session.task
        if ANGRY.search(text):
            reason = "the person is upset or asked for a person"
            return BrainReply(tool_calls=[ToolCall("escalate", {"reason": reason})])
        if WRONG.search(text):
            value: dict[str, Any] = {}
            if m := NAME.search(text):
                value["correct_name"] = m.group(1)
            if m := PHONE.search(text):
                value["correct_phone"] = m.group(0)
            return self._record("WRONG_CONTACT", value, quote_for(text, WRONG, NAME, PHONE))
        if CALLBACK.search(text):
            m = WHEN.search(text)
            return BrainReply(tool_calls=[ToolCall("schedule_callback", {
                "when": m.group(0) if m else "later", "quote": quote_for(text, CALLBACK, WHEN)})])
        if WHO.search(text):
            return BrainReply(text=f"I'm an automated billing assistant for {broker_name(task)}, calling about "
                                   f"load {task.load_id}. {ask_line(task)}")
        reply = None if HEDGE.search(text) else self._task_specific(task.exception_code, text, session)
        if reply is not None:
            self.unclear = 0
            return reply
        self.unclear += 1
        if self.unclear >= 2:
            return BrainReply(tool_calls=[ToolCall("escalate", {"reason": "could not get a clear answer"})])
        return BrainReply(text=f"Sorry, just to be sure. {ask_line(task)}")

    # ---- step 1: what to record, per exception ---------------------------------------

    def _task_specific(self, code: str, text: str, session: CallSession) -> BrainReply | None:
        if code == "DETENTION_OVERCLAIMED":
            if DISPUTE.search(text):
                value: dict[str, Any] = {"will_send_proof": bool(PROOF.search(text)),
                                         "reason": quote_for(text, DISPUTE)}
                if m := HOURS.search(text):
                    value["claimed_hours"] = float(m.group(1))
                return self._record("DETENTION_DISPUTED", value, quote_for(text, DISPUTE, HOURS, PROOF))
            if ACCEPT.search(text) and (not IDENTITY.search(text) or STRONG_YES.search(text) or amount_in(text)):
                said = amount_in(text)
                amount = said if said is not None else allowed_amount(session.task)
                return self._record("DETENTION_ACCEPTED", {"amount": amount}, quote_for(text, ACCEPT, AMOUNT))
        if code in POD_CODES:
            to = EMAIL.search(text)
            if ALREADY_SENT.search(text):
                return self._record("POD_SENT", {"to": to.group(0)} if to else {}, quote_for(text, ALREADY_SENT))
            if UNAVAILABLE.search(text):
                return self._record("POD_UNAVAILABLE", {"reason": quote_for(text, UNAVAILABLE)},
                                    quote_for(text, UNAVAILABLE))
            if WILL_SEND.search(text):
                when = WHEN.search(text)
                value = {"by": when.group(0) if when else "soon"} | ({"to": to.group(0)} if to else {})
                return self._record("POD_WILL_SEND", value, quote_for(text, WILL_SEND, WHEN))
        if code == "DETENTION_NO_EVIDENCE":
            times = TIMES.findall(text)
            if len(times) >= 2:
                signed = re.search(r"([A-Z]\.?\s?[A-Z][a-z]+) signed|signed by ([A-Z][\w. ]+)", text)
                value = {"arrived": times[0], "departed": times[1]}
                if signed:
                    value["signed_by"] = next(g for g in signed.groups() if g).strip()
                return self._record("TIMES_CONFIRMED", value, quote_for(text, TIMES))
            if WILL_SEND.search(text):
                when = WHEN.search(text)
                return self._record("WILL_SEND_SIGNED_TIMES", {"by": when.group(0) if when else "soon"},
                                    quote_for(text, WILL_SEND, WHEN))
        if code in {"LUMPER_OVER_CAP", "LUMPER_DUPLICATE"}:
            amount = amount_in(text)
            if amount is not None:
                return self._record("AMOUNT_CORRECTED", {"amount": amount}, quote_for(text, AMOUNT))
            if code == "LUMPER_OVER_CAP" and WILL_SEND.search(text):
                when = WHEN.search(text)
                return self._record("RECEIPT_WILL_SEND", {"by": when.group(0) if when else "soon"},
                                    quote_for(text, WILL_SEND, WHEN))
        if code == "OSD_NOTED":
            pieces = re.search(r"\b(\d+|one|two|three|four|five)\s+(?:cartons?|pieces?|ctns?|cases?|pallets?)",
                               text, re.I)
            if pieces:
                words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
                n = pieces.group(1).lower()
                value = {"pieces": int(words.get(n, n) if n in words else n),
                         "accepted": not re.search(r"\brefused\b", text, re.I),
                         "photos": bool(re.search(r"\bphotos?|pictures?\b", text, re.I)), "notes": text.strip()}
                return self._record("DAMAGE_DETAILS", value, text.strip())
        return None

    @staticmethod
    def _record(type_: str, value: dict[str, Any], quote: str) -> BrainReply:
        return BrainReply(tool_calls=[ToolCall("record_confirmation", {"type": type_, "value": value, "quote": quote})])

    # ---- step 2: speak about what the tools returned ---------------------------------

    def _speak_after(self, session: CallSession) -> BrainReply:
        name, args, result = session.step_results[-1]
        task = session.task
        if not result.get("ok"):
            limit = allowed_amount(task)
            if "above" in result.get("error", "") and limit is not None:
                return BrainReply(text=f"I'm sorry, I can only confirm {money(limit)} on this call, per the rate "
                                       f"confirmation. Can you accept {money(limit)}, or send proof of the extra time?")
            return BrainReply(text=f"Sorry, I didn't quite catch that. {ask_line(task)}")
        if name == "end_call":
            return BrainReply()
        if name == "escalate":
            text = "I understand. A person from our billing team will call you back. Thank you."
        elif name == "schedule_callback":
            text = f"No problem, I'll call back {args.get('when', 'later')}. Thanks."
        else:
            text = self._confirm_back(args.get("type"), result.get("confirmation", {}).get("value", {}), task.load_id)
        return BrainReply(text=text, tool_calls=[ToolCall("end_call", {})])

    @staticmethod
    def _confirm_back(type_: str | None, value: dict[str, Any], load_id: str) -> str:
        if type_ == "DETENTION_ACCEPTED":
            return f"Thank you. Just to confirm: {money(value['amount'])} for detention on load {load_id}. Goodbye."
        if type_ == "DETENTION_DISPUTED":
            hours = f" {value['claimed_hours']:g} hours" if "claimed_hours" in value else ""
            claim = f", claiming{hours}" if hours else ""
            return f"Understood, I've noted you dispute it{claim}. A person will review it. Goodbye."
        if type_ == "POD_WILL_SEND":
            return f"Great, so the signed POD for {load_id} comes {value.get('by', 'soon')}. Thank you, goodbye."
        if type_ == "POD_SENT":
            return "Thanks, I'll ask our team to check for it. Goodbye."
        if type_ == "WRONG_CONTACT":
            who = value.get("correct_name") or "the right person"
            return f"Sorry about that, I'll reach out to {who}. Thank you."
        return "Thank you, I've noted that. Goodbye."
