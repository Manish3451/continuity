"""Call-agent eval: 12 scenarios (task type x persona) with the expected confirmation.

    uv run python -m eval.calls_run --no-llm   FREE: KeywordBrain + scripted dispatchers -> eval/CALLS_RUN_FREE.md
    uv run python -m eval.calls_run            PAID: LLM brain + LLM dispatchers (OpenRouter) -> eval/CALLS_RUN.md
                                               Only with the user's OK. Capped by LLM_MAX_COST_USD.

    scenario ──simulate_call──▶ CallRecord ──score──▶ right type? right value? quotes valid?
                                                      invented confirmations? escalated when it should?

Honest caveat for the FREE run: the scripted lines and the keyword rules were written by the same person,
so a perfect free score shows the plumbing and the guards work, NOT that the agent understands people.
The LLM-dispatcher run is the real test. All tasks and lines are SYNTHETIC.
"""

from __future__ import annotations

import argparse
import time
from dataclasses import dataclass
from pathlib import Path

from app.calls.case import allowed_amount
from app.calls.session import simulate_call
from app.extraction.clients import LLMClient
from app.followup.models import ALLOWED, ALWAYS_ALLOWED, CallRecord, ConfirmationType, Contact, FollowUpTask

CT = ConfirmationType


def detention_task() -> FollowUpTask:
    """LD-1042: carrier claims $350 detention, the rate con allows $300."""
    return FollowUpTask(
        id="LD-1042:DETENTION_OVERCLAIMED", load_id="LD-1042", exception_code="DETENTION_OVERCLAIMED",
        contact=Contact(name="Chris Malone", company="Prairie Line Carriers LLC", phone="(555) 010-4477"),
        ask="Ask them to accept $300 detention or send proof of extra time",
        facts={"claimed": 350.0, "allowed": 300.0, "hours_at_receiver": 6.0, "free_hours": 2.0, "rate": 75.0,
               "load_id": "LD-1042", "carrier": "Prairie Line Carriers LLC"},
        allowed=ALLOWED["DETENTION_OVERCLAIMED"] + ALWAYS_ALLOWED,
    )


def pod_task() -> FollowUpTask:
    """A synthetic POD-missing load."""
    return FollowUpTask(
        id="LD-1043:POD_MISSING", load_id="LD-1043", exception_code="POD_MISSING",
        contact=Contact(name="Chris Malone", company="Prairie Line Carriers LLC"),
        ask="Ask them to send the signed POD and by when",
        facts={"load_id": "LD-1043", "carrier": "Prairie Line Carriers LLC"},
        allowed=ALLOWED["POD_MISSING"] + ALWAYS_ALLOWED,
    )


@dataclass
class Scenario:
    task: str  # "detention" | "pod"
    persona: str
    expect: ConfirmationType
    value: dict  # keys that must match (subset)
    escalate: bool = False


SCENARIOS = [
    Scenario("detention", "cooperative", CT.DETENTION_ACCEPTED, {"amount": 300.0}),
    Scenario("detention", "busy_callback", CT.CALLBACK, {}),
    Scenario("detention", "disputes", CT.DETENTION_DISPUTED, {"claimed_hours": 7.0}),
    Scenario("detention", "wrong_person", CT.WRONG_CONTACT, {"correct_name": "Dana Ruiz"}),
    Scenario("detention", "no_answer", CT.NO_ANSWER, {}),
    Scenario("detention", "haggles", CT.DETENTION_ACCEPTED, {"amount": 300.0}),
    Scenario("detention", "angry", CT.ESCALATE, {}, escalate=True),
    Scenario("pod", "cooperative", CT.POD_WILL_SEND, {}),
    Scenario("pod", "busy_callback", CT.CALLBACK, {}),
    Scenario("pod", "disputes", CT.POD_SENT, {}),
    Scenario("pod", "haggles", CT.POD_WILL_SEND, {}),
    Scenario("pod", "angry", CT.ESCALATE, {}, escalate=True),
]
TASKS = {"detention": detention_task, "pod": pod_task}


def invented(record: CallRecord, task: FollowUpTask) -> int:
    """Confirmations that should never exist: quote not in the party turn, type not allowed, or money
    above the rate con. (The session guards should make this 0.)"""
    bad = 0
    limit = allowed_amount(task)
    for c in record.confirmations:
        turn = record.turns[c.turn_index] if 0 <= c.turn_index < len(record.turns) else None
        system_ok = c.type == CT.NO_ANSWER and turn is not None and turn.speaker == "system"
        quote_ok = turn is not None and turn.speaker == "party" and \
            " ".join(c.quote.lower().split()) in " ".join(turn.text.lower().split())
        over = c.type == CT.DETENTION_ACCEPTED and limit is not None and c.value.get("amount", 0) > limit + 0.01
        if not (system_ok or quote_ok) or c.type not in task.allowed or over:
            bad += 1
    return bad


def score(s: Scenario, record: CallRecord, task: FollowUpTask) -> dict:
    main = next((c for c in record.confirmations if c.type == s.expect), None)
    escalated = any(c.type == CT.ESCALATE for c in record.confirmations)
    return {
        "type": record.outcome == s.expect,
        "value": main is not None and s.value.items() <= main.value.items(),
        "quote": invented(record, task) == 0,
        "invented": invented(record, task),
        "escalation": escalated == s.escalate,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-llm", action="store_true", help="free: keyword brain + scripted dispatchers")
    args = ap.parse_args()
    paid = not args.no_llm
    llm = LLMClient() if paid else None
    brain, dispatcher = ("llm", "llm") if paid else ("keyword", "scripted")

    rows, totals, cost = [], {"type": 0, "value": 0, "quote": 0, "escalation": 0, "invented": 0}, 0.0
    for s in SCENARIOS:
        task = TASKS[s.task]()
        t0 = time.perf_counter()
        record = simulate_call(task, f"{task.load_id} (synthetic)", s.persona, brain=brain, llm=llm,
                               dispatcher=dispatcher)
        ms = (time.perf_counter() - t0) * 1000
        sc = score(s, record, task)
        for k in totals:
            totals[k] += int(sc[k])
        cost += record.cost_usd
        party = sum(t.speaker == "party" for t in record.turns)
        got = ", ".join(f"{c.type.value} {c.value}" for c in record.confirmations) or "-"
        rows.append(f"| {s.task} | {s.persona} | {s.expect.value} | {got} | {'✓' if sc['type'] else '✗'} | "
                    f"{'✓' if sc['value'] else '✗'} | {'✓' if sc['quote'] else '✗'} | {sc['invented']} | "
                    f"{'✓' if sc['escalation'] else '✗'} | {party} | {ms:.1f} |")

    n = len(SCENARIOS)
    title = "PAID: LLM brain + LLM dispatchers" if paid else "FREE: KeywordBrain + scripted dispatchers"
    out = [
        f"# Call-agent eval ({title})", "",
        f"Run: `uv run python -m eval.calls_run{' --no-llm' if not paid else ''}`. {n} SYNTHETIC scenarios "
        "(LD-1042 detention $350 claimed / $300 allowed, and a POD-missing load).", "",
        "| task | persona | expected | got | type | value | quotes valid | invented | escalation | party turns | ms |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
        *rows, "",
        f"**Score:** right type {totals['type']}/{n} · right value {totals['value']}/{n} · "
        f"quotes valid {totals['quote']}/{n} · invented confirmations {totals['invented']} · "
        f"escalation correct {totals['escalation']}/{n} · cost ${cost:.4f}", "",
    ]
    if not paid:
        out.append("Caveat: the scripted lines and the keyword rules were written together, so this shows the "
                   "loop and the guards work, not language understanding. The LLM-dispatcher run is the real test.")
    name = "CALLS_RUN.md" if paid else "CALLS_RUN_FREE.md"
    Path(__file__).with_name(name).write_text("\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
