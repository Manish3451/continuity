"""Sprint C1 (email): a chase email DRAFT for a follow-up task. Templates only, no LLM, no sending.

    FollowUpTask + LoadState ──▶ build_draft()
                                   ├─ to       the dispatcher's email from the rate con (or "")
                                   ├─ subject  "LD-1043: signed POD needed"
                                   ├─ body     greeting, what we need, the facts + document quotes,
                                   │           what reply settles it, signature placeholder
                                   └─ mailto   "mailto:ops@...?subject=...&body=..." (URL-encoded)

One template per exception family:
    POD_MISSING  POD_UNSIGNED  OSD_NOTED  LINEHAUL_MISMATCH  LUMPER_*  DETENTION_*  RATE_CON_MISSING
    anything else → a short generic email built from the task's "ask"

Same rule as the call agent: only numbers from task.facts and quotes from the load's documents.
Continuity does not send the email. A person copies it or opens it in their mail app.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any
from urllib.parse import quote

from app.followup.models import FollowUpTask
from app.rules import billable_hours
from app.store import LoadState

SIGNATURE = "Thank you,\n[Your name]\n[Your brokerage], billing\n[Your phone]"

DOC_NAMES = {"rate_confirmation": "Rate con", "pod": "POD", "lumper_receipt": "Lumper receipt",
             "detention_receipt": "Detention invoice"}


@dataclass
class EmailDraft:
    to: str
    subject: str
    body: str
    mailto: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def money(x: Any) -> str:
    return f"${float(x):,.2f}"


def mailto_url(to: str, subject: str, body: str) -> str:
    """mailto: link (RFC 6068). Spaces become %20, line breaks %0D%0A, "&" and "?" are escaped."""
    crlf = body.replace("\r\n", "\n").replace("\n", "\r\n")
    query = f"subject={quote(subject, safe='')}&body={quote(crlf, safe='')}"
    return f"mailto:{quote(to, safe='@')}?{query}"


# ---------- document quotes ----------


def quote_line(state: LoadState, doc_type: str, field: str) -> str | None:
    """'- POD, page 1 line 5: "Time in: 08:00"' for the first document with that field, or None."""
    for doc in state.documents:
        f = doc.fields.get(field) if doc.doc_type == doc_type else None
        ev = (f or {}).get("evidence") or {}
        if ev.get("quote"):
            name = DOC_NAMES.get(doc_type, doc_type)
            return f'- {name}, page {ev.get("page")} line {ev.get("line")}: "{ev["quote"]}"'
    return None


def quotes(state: LoadState, wanted: list[tuple[str, str]]) -> list[str]:
    """Quote lines for (doc type, field) pairs, skipping missing ones and repeats of the same line."""
    out: list[str] = []
    for doc_type, field in wanted:
        line = quote_line(state, doc_type, field)
        if line and line not in out:
            out.append(line)
    return out


# ---------- one template per exception family ----------
# Each returns (subject end, what we need, facts lines, how to settle it).

Parts = tuple[str, str, list[str], list[str]]


def _pod_missing(f: dict, state: LoadState) -> Parts:
    return ("signed POD needed",
            "We do not have a proof of delivery (POD) yet. "
            "Our customer will not pay the invoice without it.",
            [],
            ["Reply with the signed POD attached, or tell us the date you will send it."])


def _pod_unsigned(f: dict, state: LoadState) -> Parts:
    return ("signed POD needed",
            "The POD we have has no receiver signature, "
            "so our customer will not accept it.",
            quotes(state, [("pod", "receiver_signed")]),
            ["Reply with the signed copy of the POD attached, or tell us the date you will send it."])


def _osd(f: dict, state: LoadState) -> Parts:
    notes = f.get("osd_notes") or "a piece count difference"
    facts = []
    if f.get("pieces_expected") is not None and f.get("pieces_delivered") is not None:
        facts.append(f"Pieces shipped: {f['pieces_expected']}. Pieces received: {f['pieces_delivered']}.")
    return ("damage noted on the POD",
            f"The POD notes: {notes}. We need the details before we can bill.",
            facts + quotes(state, [("pod", "osd_notes"), ("pod", "pieces_delivered")]),
            ["Reply with how many pieces were affected, whether the receiver accepted or refused them, "
             "and photos if you have them."])


def _linehaul(f: dict, state: LoadState) -> Parts:
    return ("linehaul rate does not match",
            "The linehaul on the rate con does not match our load record.",
            [f"The rate con says {money(f['rate_con'])}. Our load record says {money(f['tms'])}."]
            + quotes(state, [("rate_confirmation", "linehaul")]),
            ["Reply to confirm the correct linehaul amount.",
             "Or send a corrected rate con signed by both sides."])


def _lumper(f: dict, state: LoadState, code: str) -> Parts:
    wanted = [("lumper_receipt", "amount"), ("rate_confirmation", "lumper_max")]
    if code == "LUMPER_OVER_CAP":
        return ("lumper above the rate con cap",
                "The lumper charge is above what the rate con allows.",
                [f"Your lumper receipt is {money(f['amount'])}. The rate con caps lumper at {money(f['cap'])}."]
                + quotes(state, wanted),
                [f"Reply to confirm the correct amount (up to {money(f['cap'])}).",
                 "Or send the full lumper receipt and the reason for the extra cost."])
    if code == "LUMPER_DUPLICATE":
        return ("possible duplicate lumper receipt",
                "We have two lumper receipts that look the same.",
                [f"Both are for {money(f['amount'])}, dated {f['date']}."] + quotes(state, wanted[:1]),
                ["Reply to tell us which receipt is correct, and whether it was paid once or twice."])
    return ("lumper charge",
            "We have a question about the lumper charge.",
            ([f"The lumper receipt is {money(f['amount'])}."] if "amount" in f else []) + quotes(state, wanted),
            ["Reply to confirm the lumper amount, and attach the receipt."])


def _detention(f: dict, state: LoadState, code: str) -> Parts:
    wanted = [("detention_receipt", "amount"), ("pod", "arrived_at"), ("pod", "departed_at"),
              ("rate_confirmation", "detention_rate_per_hour")]
    if code == "DETENTION_OVERCLAIMED":
        hours, free = float(f["hours_at_receiver"]), float(f["free_hours"])
        return ("detention amount does not match the rate con",
                "The detention claimed is more than the rate con allows.",
                [f"Your detention invoice claims {money(f['claimed'])}. The rate con allows {money(f['allowed'])} "
                 f"({hours:g} h at receiver - {free:g} h free = {billable_hours(hours, free):g} h "
                 f"x {money(f['rate'])}/h)."] + quotes(state, wanted),
                [f'Reply "We accept {money(f["allowed"])} detention for {f["load_id"]}."',
                 "Or send proof of the extra time, such as a gate log or a POD with signed in and out times."])
    if code == "DETENTION_NO_EVIDENCE":
        return ("in and out times needed for detention",
                "We cannot check the detention: the POD has no in and out times.",
                [f"Your detention invoice claims {money(f['claimed'])}."] + quotes(state, wanted[:1]),
                ["Reply with the arrival and departure times at the receiver, and who signed for them.",
                 "Or send a POD or gate log with signed in and out times."])
    return ("detention charge",
            "We have a question about the detention charge.",
            quotes(state, wanted),
            ["Reply to confirm the detention amount, with proof of the time at the receiver."])


def _rate_con_missing(f: dict, state: LoadState) -> Parts:
    return ("signed rate con needed",
            "We do not have a signed rate confirmation, "
            "so we cannot check the carrier pay.",
            [],
            ["Reply with the signed rate con attached."])


def _generic(f: dict, state: LoadState, task: FollowUpTask) -> Parts:
    return ("follow-up needed", "We need one thing from you to close it out.",
            [task.ask], ["Reply to this email with the answer or the document."])


def parts_for(task: FollowUpTask, state: LoadState) -> Parts:
    code, f = task.exception_code, {"load_id": task.load_id, **task.facts}
    try:
        if code == "POD_MISSING":
            return _pod_missing(f, state)
        if code == "POD_UNSIGNED":
            return _pod_unsigned(f, state)
        if code == "OSD_NOTED":
            return _osd(f, state)
        if code == "LINEHAUL_MISMATCH":
            return _linehaul(f, state)
        if code == "RATE_CON_MISSING":
            return _rate_con_missing(f, state)
        if code.startswith("LUMPER_"):
            return _lumper(f, state, code)
        if code.startswith("DETENTION_"):
            return _detention(f, state, code)
    except (KeyError, TypeError, ValueError):
        pass  # a fact is missing: the generic email still says what we need, without numbers
    return _generic(f, state, task)


# ---------- the draft ----------


def greeting(task: FollowUpTask) -> str:
    name = (task.contact.name or "").strip() if task.contact else ""
    return f"Hi {name.split()[0]}," if name else "Hello,"


def build_draft(task: FollowUpTask, state: LoadState) -> EmailDraft:
    """The whole email, ready to copy. Plain text, short lines, US business English."""
    subject_end, need, facts, settle = parts_for(task, state)
    to = (task.contact.email or "").strip() if task.contact else ""
    carrier = task.facts.get("carrier")
    lines = [greeting(task), "",
             f"We are closing out billing for load {task.load_id}" + (f" ({carrier})" if carrier else "") + ". " + need]
    if facts:
        lines += ["", "What we have:"] + [x if x.startswith("- ") else f"- {x}" for x in facts]
    lines += ["", "To settle it, please do one of these:" if len(settle) > 1 else "To settle it:"]
    lines += [f"- {x}" for x in settle]
    lines += ["", f"Please keep {task.load_id} in the subject line when you reply.", "", SIGNATURE]
    body = "\n".join(lines)
    subject = f"{task.load_id}: {subject_end}"
    return EmailDraft(to=to, subject=subject, body=body, mailto=mailto_url(to, subject, body))
