"""The call agent: opening disclosure, personas, the confirmation guards, and a faked LLM brain.

No real API calls: the LLM is an httpx.MockTransport that returns tool calls we wrote.
Tasks are built by hand here (SYNTHETIC, the LD-1042 story), not by tasks.py.
"""

from __future__ import annotations

import json

import httpx
import pytest

from app.calls.brains import KeywordBrain, chat_with_tools
from app.calls.session import MAX_TURNS, PERSONAS, CallSession, simulate_call
from app.calls.tools import TOOL_SPECS
from app.extraction import clients
from app.extraction.clients import LLMClient
from app.followup.models import ALLOWED, ALWAYS_ALLOWED, ConfirmationType, Contact, FollowUpTask

CT = ConfirmationType


def detention_task() -> FollowUpTask:
    return FollowUpTask(
        id="LD-1042:DETENTION_OVERCLAIMED", load_id="LD-1042", exception_code="DETENTION_OVERCLAIMED",
        contact=Contact(name="Chris Malone", company="Prairie Line Carriers LLC", phone="(555) 010-4477"),
        ask="Ask them to accept $300 detention or send proof of extra time",
        facts={"claimed": 350.0, "allowed": 300.0, "hours_at_receiver": 6.0, "free_hours": 2.0, "rate": 75.0,
               "load_id": "LD-1042", "carrier": "Prairie Line Carriers LLC"},
        allowed=ALLOWED["DETENTION_OVERCLAIMED"] + ALWAYS_ALLOWED,
    )


def pod_task() -> FollowUpTask:
    return FollowUpTask(
        id="LD-1043:POD_MISSING", load_id="LD-1043", exception_code="POD_MISSING",
        contact=Contact(name="Chris Malone"), ask="Ask them to send the signed POD and by when",
        facts={"load_id": "LD-1043", "carrier": "Prairie Line Carriers LLC"},
        allowed=ALLOWED["POD_MISSING"] + ALWAYS_ALLOWED,
    )


def quotes_valid(record) -> bool:
    """Every confirmation's quote is inside the party turn it points at (system NO_ANSWER excepted)."""
    for c in record.confirmations:
        turn = record.turns[c.turn_index]
        if c.type == CT.NO_ANSWER and turn.speaker == "system":
            continue
        if turn.speaker != "party" or " ".join(c.quote.lower().split()) not in " ".join(turn.text.lower().split()):
            return False
    return True


# ---------- opening + personas (keyword brain, scripted dispatchers: free) ----------


def test_opening_discloses_automated_assistant_and_load():
    s = CallSession(detention_task(), "LD-1042 summary", brain="keyword")
    text = s.start()
    assert "automated" in text.lower() and "assistant" in text.lower()
    assert "LD-1042" in text and "$300" in text
    assert s.record.turns[0].speaker == "agent" and s.record.brain == "keyword"


def test_personas_listed():
    assert {"cooperative", "busy_callback", "disputes", "wrong_person", "no_answer"} <= PERSONAS.keys()


@pytest.mark.parametrize("make,persona,ctype,value", [
    (detention_task, "cooperative", CT.DETENTION_ACCEPTED, {"amount": 300.0}),
    (detention_task, "busy_callback", CT.CALLBACK, {"when": "in an hour"}),
    (detention_task, "disputes", CT.DETENTION_DISPUTED, {"claimed_hours": 7.0, "will_send_proof": True}),
    (detention_task, "wrong_person", CT.WRONG_CONTACT, {"correct_name": "Dana Ruiz", "correct_phone": "555-010-9000"}),
    (detention_task, "no_answer", CT.NO_ANSWER, {}),
    (detention_task, "haggles", CT.DETENTION_ACCEPTED, {"amount": 300.0}),
    (detention_task, "angry", CT.ESCALATE, {}),
    (pod_task, "cooperative", CT.POD_WILL_SEND, {"by": "tonight"}),
    (pod_task, "busy_callback", CT.CALLBACK, {"when": "in an hour"}),
    (pod_task, "disputes", CT.POD_SENT, {}),
    (pod_task, "wrong_person", CT.WRONG_CONTACT, {"correct_name": "Dana Ruiz"}),
    (pod_task, "no_answer", CT.NO_ANSWER, {}),
])
def test_persona_outcomes(make, persona, ctype, value):
    record = simulate_call(make(), "summary", persona, brain="keyword")
    assert record.status == "ended" and record.ended_at is not None
    assert record.outcome == ctype
    assert len(record.confirmations) == 1
    c = record.confirmations[0]
    assert c.type == ctype and value.items() <= c.value.items()
    assert quotes_valid(record)
    assert record.mode == f"simulated:{persona}"


def test_no_answer_is_a_system_outcome():
    record = simulate_call(pod_task(), "summary", "no_answer", brain="keyword")
    assert [t.speaker for t in record.turns] == ["system"]
    assert record.confirmations[0].by == "system"


def test_hedge_is_not_a_confirmation():
    s = CallSession(pod_task(), "summary", brain="keyword")
    s.start()
    r = s.turn("Maybe, I'll check with the driver.")
    assert r.confirmations == [] and not r.done


def test_session_ends_after_max_turns():
    s = CallSession(pod_task(), "summary", brain="keyword")
    s.start()
    s.brain.unclear = -100  # never escalate for confusion: only the turn cap can end it
    for _ in range(MAX_TURNS):
        r = s.turn("Hmm.")
    assert r.done and s.record.status == "ended"
    assert s.record.outcome == CT.ESCALATE
    assert s.turn("hello?").done


# ---------- the guards (tools.py) ----------


def started(task=None) -> CallSession:
    s = CallSession(task or detention_task(), "summary", brain="keyword")
    s.start()
    s.record.turns.append(s.record.turns[0].model_copy(update={"speaker": "party", "text": "Yeah, $300 is fine."}))
    return s


def test_invented_quote_rejected():
    s = started()
    r = s.tools.run("record_confirmation", {"type": "DETENTION_ACCEPTED", "value": {"amount": 300},
                                            "quote": "I agree to $300 and waive everything"})
    assert r["ok"] is False and "quote" in r["error"]
    assert s.record.confirmations == []


def test_quote_is_case_and_space_insensitive():
    s = started()
    r = s.tools.run("record_confirmation", {"type": "DETENTION_ACCEPTED", "value": {"amount": 300},
                                            "quote": "  YEAH,   $300 is FINE  "})
    assert r["ok"] is True and s.record.confirmations[0].turn_index == 1


def test_disallowed_type_rejected():
    s = started()
    r = s.tools.run("record_confirmation", {"type": "POD_SENT", "value": {}, "quote": "Yeah, $300 is fine."})
    assert r["ok"] is False and "not allowed" in r["error"]


def test_agent_cannot_record_no_answer():
    s = started()
    r = s.tools.run("record_confirmation", {"type": "NO_ANSWER", "quote": "Yeah, $300 is fine."})
    assert r["ok"] is False


def test_amount_above_allowed_rejected():
    s = started()
    s.record.turns.append(s.record.turns[1].model_copy(update={"text": "OK, $350 then."}))
    r = s.tools.run("record_confirmation", {"type": "DETENTION_ACCEPTED", "value": {"amount": 350},
                                            "quote": "OK, $350 then."})
    assert r["ok"] is False and "above" in r["error"] and "$300" in r["error"]
    assert s.record.confirmations == []


def test_amount_must_be_said_or_proposed():
    s = started()
    r = s.tools.run("record_confirmation", {"type": "DETENTION_ACCEPTED", "value": {"amount": 250},
                                            "quote": "Yeah, $300 is fine."})
    assert r["ok"] is False


def test_unknown_tool_and_bad_args_never_raise():
    s = started()
    assert s.tools.run("delete_load", {})["ok"] is False
    assert s.tools.run("record_confirmation", None)["ok"] is False
    assert s.tools.run("record_confirmation", {"type": "DETENTION_ACCEPTED", "value": {"amount": "lots"},
                                               "quote": "Yeah"})["ok"] is False


# ---------- a faked LLM brain (httpx.MockTransport) ----------


def tool_call(name, args, i=0):
    return {"id": f"tc{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def fake_llm(replies: list[dict], seen: list[dict] | None = None) -> LLMClient:
    """Each request pops the next assistant message; every reply costs $0.001."""
    queue = list(replies)

    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(json.loads(request.content))
        msg = queue.pop(0) if queue else {"role": "assistant", "content": "Goodbye."}
        return httpx.Response(200, json={"model": "fake/model", "choices": [{"message": msg}],
                                         "usage": {"prompt_tokens": 900, "completion_tokens": 40, "cost": 0.001}})

    return LLMClient(api_key="test", model="fake/model", transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def fresh_meter(monkeypatch):
    monkeypatch.setattr(clients, "_meter", clients.CostMeter(limit_usd=5.0))


def test_llm_brain_records_confirmation_and_cost():
    seen: list[dict] = []
    llm = fake_llm([
        {"role": "assistant", "content": "", "tool_calls": [
            tool_call("record_confirmation", {"type": "DETENTION_ACCEPTED", "value": {"amount": 300},
                                              "quote": "$300 is fine"})]},
        {"role": "assistant", "content": "Thanks, that's $300 confirmed. Goodbye.",
         "tool_calls": [tool_call("end_call", {}, 1)]},
    ], seen)
    s = CallSession(detention_task(), "summary", brain="llm", llm=llm)
    s.start()
    r = s.turn("Yeah, $300 is fine.")
    assert r.done and r.agent_text == "Thanks, that's $300 confirmed. Goodbye."
    assert [c.type for c in r.confirmations] == [CT.DETENTION_ACCEPTED]
    assert s.record.brain == "llm:fake/model" and s.record.outcome == CT.DETENTION_ACCEPTED
    assert s.record.cost_usd == pytest.approx(0.002)
    assert seen[0]["tools"] == TOOL_SPECS and seen[0]["messages"][0]["role"] == "system"
    assert seen[1]["messages"][-1]["role"] == "tool"  # the tool result went back to the model


def test_llm_invented_confirmation_is_not_spoken_or_recorded():
    llm = fake_llm([
        {"role": "assistant", "content": "Great, $350 confirmed!", "tool_calls": [
            tool_call("record_confirmation", {"type": "DETENTION_ACCEPTED", "value": {"amount": 350},
                                              "quote": "350 is what I want"}),
            tool_call("end_call", {}, 1)]},
        {"role": "assistant", "content": "I can only confirm $300 on this call. Can you accept $300?"},
    ])
    s = CallSession(detention_task(), "summary", brain="llm", llm=llm)
    s.start()
    r = s.turn("I want 350.")
    assert r.confirmations == [] and not r.done
    assert "350 confirmed" not in r.agent_text and "$300" in r.agent_text


def test_llm_error_hands_over_to_a_person():
    llm = LLMClient(api_key="test", model="fake/model",
                    transport=httpx.MockTransport(lambda r: httpx.Response(400, text="bad request")))
    s = CallSession(pod_task(), "summary", brain="llm", llm=llm)
    s.start()
    r = s.turn("Sure.")
    assert r.done and s.record.outcome == CT.ESCALATE and "person" in r.agent_text


def test_chat_with_tools_needs_a_key():
    with pytest.raises(clients.ClientError):
        chat_with_tools(LLMClient(api_key="", model="x"), [], TOOL_SPECS)


def test_brain_auto_without_key_is_keyword(monkeypatch):
    monkeypatch.setattr("app.calls.session.config.get", lambda key, default="": "")
    s = CallSession(pod_task(), "summary")
    assert isinstance(s.brain, KeywordBrain) and s.record.brain == "keyword"


# --- added by the coordinator: damage and lumper tasks get their own scripted lines ---

import pytest as _pytest  # noqa: E402

from app.calls.session import simulate_call as _simulate  # noqa: E402
from app.followup.models import ALLOWED as _ALLOWED  # noqa: E402
from app.followup.models import ALWAYS_ALLOWED as _ALWAYS  # noqa: E402
from app.followup.models import Contact as _Contact  # noqa: E402
from app.followup.models import FollowUpTask as _Task  # noqa: E402


@_pytest.mark.parametrize("code,persona,expected,value", [
    ("OSD_NOTED", "cooperative", "DAMAGE_DETAILS", {"pieces": 2}),
    ("OSD_NOTED", "disputes", "DAMAGE_DETAILS", {"pieces": 2}),
    ("LUMPER_OVER_CAP", "cooperative", "AMOUNT_CORRECTED", {"amount": 240.0}),
    ("LUMPER_OVER_CAP", "disputes", "RECEIPT_WILL_SEND", {"by": "today"}),
])
def test_damage_and_lumper_scripts(code, persona, expected, value):
    task = _Task(id=f"t:{code}", load_id="LD-1045", exception_code=code, ask="ask",
                 facts={"load_id": "LD-1045", "amount": 300, "cap": 250},
                 allowed=_ALLOWED[code] + _ALWAYS, contact=_Contact(name="Chris Malone"))
    record = _simulate(task, "summary", persona, brain="keyword")
    assert record.outcome == expected
    got = record.confirmations[0].value
    assert all(got[k] == v for k, v in value.items())


@_pytest.mark.parametrize("said,expected", [
    ("Yeah this is Chris.", []),
    ("Yes, speaking.", []),
    ("Yeah this is Chris, and $300 is fine.", ["DETENTION_ACCEPTED"]),
    ("Yes, that works.", ["DETENTION_ACCEPTED"]),
])
def test_identity_line_is_not_a_yes(said, expected):
    """Found in the Earshot end-to-end test: answering WHO you are was recorded as accepting $300."""
    from app.calls.session import CallSession

    task = _Task(id="t:det", load_id="LD-1042", exception_code="DETENTION_OVERCLAIMED", ask="ask",
                 facts={"load_id": "LD-1042", "claimed": 350.0, "allowed": 300.0, "hours_at_receiver": 6,
                        "free_hours": 2, "rate": 75.0},
                 allowed=_ALLOWED["DETENTION_OVERCLAIMED"] + _ALWAYS, contact=_Contact(name="Chris Malone"))
    s = CallSession(task, "summary", brain="keyword")
    s.start()
    assert [c.type for c in s.turn(said).confirmations] == expected
