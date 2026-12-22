"""Extra JSON shapes for the new web pages (Sprint A). Read-only: nothing here changes a load.

    LoadState ──▶ line_items()  customer line + carrier line side by side, margin, held or ready, evidence
              ──▶ money()       how much is held, how much is ready to bill
              ──▶ checks()      the 8 rules as a pass / held list
              ──▶ activity()    the audit log in plain English
    Store     ──▶ followups()   every chase task across all loads
    file      ──▶ document_text()  the parsed pages and lines, with which fields came from which line

Which exception holds which line:
    LINEHAUL_MISMATCH        → linehaul
    LUMPER_*                 → lumper
    DETENTION_*              → detention
    any other BLOCK          → every line (no POD, unsigned POD, damage, not delivered: nothing can be billed)
    WARN (e.g. date mismatch) → holds nothing, shown as a warning
"""

from __future__ import annotations

from typing import Any

from app.extraction.parsers import ParseError, parse_file
from app.followup.models import TaskStatus
from app.followup.resolve import is_open
from app.models import LoadException, Severity
from app.rules import RULES
from app.store import LoadState, Store

KINDS = ("linehaul", "detention", "lumper")

# which document fields back each kind of line: (document type, field name)
EVIDENCE_FIELDS: dict[str, list[tuple[str, str]]] = {
    "linehaul": [("rate_confirmation", "linehaul")],
    "detention": [("pod", "arrived_at"), ("pod", "departed_at"), ("rate_confirmation", "detention_rate_per_hour"),
                  ("rate_confirmation", "detention_free_hours"), ("detention_receipt", "amount")],
    "lumper": [("lumper_receipt", "amount"), ("rate_confirmation", "lumper_max")],
}

CHECK_NAMES = {
    "rule_required_documents": "All required documents are here",
    "rule_load_delivered": "The load was delivered",
    "rule_pod_signed": "The POD is signed",
    "rule_pod_osd": "No overage, shortage or damage noted",
    "rule_linehaul_matches": "Linehaul matches the load record",
    "rule_delivery_date_matches": "Delivery date matches",
    "rule_lumper": "Lumper was agreed and has a receipt",
    "rule_detention": "Detention has evidence and fits the rate con",
}


def line_kind(description: str) -> str:
    d = description.lower()
    return next((k for k in KINDS if k in d), "other")


def code_kind(code: str) -> str:
    if code == "LINEHAUL_MISMATCH":
        return "linehaul"
    for k in ("lumper", "detention"):
        if code.lower().startswith(k):
            return k
    return "all"


def _open(state: LoadState) -> list[LoadException]:
    return [e for e in (state.result.exceptions if state.result else []) if is_open(state, e)]


def _holds(state: LoadState, kind: str) -> list[str]:
    """Codes of open BLOCK exceptions that stop this kind of line from being billed."""
    return [e.code for e in _open(state)
            if e.severity == Severity.BLOCK and code_kind(e.code) in (kind, "all")]


def _evidence(state: LoadState, kind: str) -> list[dict[str, Any]]:
    out = []
    for doc in state.documents:
        for doc_type, field in EVIDENCE_FIELDS.get(kind, []):
            if doc.doc_type != doc_type or field not in doc.fields:
                continue
            f = doc.fields[field]
            ev = f.get("evidence") or {}
            out.append({"document": doc.filename, "doc_type": doc_type, "field": field, "value": f.get("value"),
                        "page": ev.get("page"), "line": ev.get("line"), "quote": ev.get("quote")})
    return out


def _confirmations(state: LoadState, kind: str) -> list[dict[str, Any]]:
    """Quotes from calls that settled an exception on this kind of line."""
    out = []
    for task in state.tasks:
        if code_kind(task.exception_code) != kind:
            continue
        for c in task.confirmations:
            out.append({"type": str(c.type), "quote": c.quote, "by": c.by, "at": c.at.isoformat(), "value": c.value})
    return out


def _resolved_by(state: LoadState, kind: str) -> str | None:
    hows = [r.how for code, r in state.resolutions.items() if code_kind(code) == kind]
    return hows[-1] if hows else None


def line_items(state: LoadState) -> list[dict[str, Any]]:
    """Customer and carrier lines paired by kind (the n-th lumper line with the n-th lumper line)."""
    r = state.result
    if r is None:
        return []
    cust: dict[str, list] = {}
    carr: dict[str, list] = {}
    for x in r.customer_invoice:
        cust.setdefault(line_kind(x.description), []).append(x)
    for x in r.carrier_pay:
        carr.setdefault(line_kind(x.description), []).append(x)
    rows = []
    for kind in [*KINDS, "other"]:
        a, b = cust.get(kind, []), carr.get(kind, [])
        for i in range(max(len(a), len(b))):
            c = a[i] if i < len(a) else None
            p = b[i] if i < len(b) else None
            held = _holds(state, kind)
            resolved = _resolved_by(state, kind)
            rows.append({
                "kind": kind,
                "customer": c.model_dump(mode="json") if c else None,
                "carrier": p.model_dump(mode="json") if p else None,
                "margin": round((c.amount if c else 0.0) - (p.amount if p else 0.0), 2),
                "status": "held" if held else ("confirmed" if resolved else "ready"),
                "held_by": held,
                "resolved_by": resolved,
                "evidence": _evidence(state, kind),
                "confirmations": _confirmations(state, kind),
            })
    return rows


def money(state: LoadState) -> dict[str, float]:
    rows = line_items(state)
    held = round(sum((x["customer"] or {}).get("amount", 0.0) for x in rows if x["status"] == "held"), 2)
    total = round(sum((x["customer"] or {}).get("amount", 0.0) for x in rows), 2)
    return {"held_total": held, "ready_total": round(total - held, 2)}


def checks(state: LoadState) -> list[dict[str, Any]]:
    """Each rule re-run on its own, so the page can list all 8, the passing ones too."""
    if state.bundle is None:
        return []
    out = []
    for rule in RULES:
        fired = rule(state.bundle)
        open_ = [e for e in fired if is_open(state, e)]
        if not fired:
            status = "passed"
        elif not open_:
            status = "resolved"
        elif all(e.severity != Severity.BLOCK for e in open_):
            status = "warning"
        else:
            status = "held"
        out.append({"rule": rule.__name__, "name": CHECK_NAMES.get(rule.__name__, rule.__name__),
                    "status": status, "codes": [e.code for e in fired],
                    "messages": [e.message for e in fired]})
    return out


def _actor(actor: str) -> str:
    return actor.split(":", 1)[1] if ":" in actor else actor


def activity_text(action: str, actor: str, d: dict[str, Any]) -> str:
    who = _actor(actor)
    how = {"documents": "a new document", "confirmation": "a confirmation on the call", "person": who}
    texts = {
        "documents_uploaded": lambda: f"{len(d.get('files', []))} file(s) uploaded by {who}",
        "exception_found": lambda: d.get("message") or f"Problem found: {d.get('code', '')}",
        "reopened": lambda: f"Reopened {d.get('code', '')}: the documents changed",
        "needs_human": lambda: "Sent to a person to decide",
        "earshot_job_created": lambda: "Call handed to Earshot",
        "call_started": lambda: "Call started",
        "call_ended": lambda: f"Call ended{': ' + d['outcome'] if d.get('outcome') else ''}",
        "confirmation": lambda: f"Confirmed on the call: “{d['quote']}”" if d.get("quote") else "Confirmed on the call",
        "confirmation_rejected": lambda: "A confirmation was rejected: the quote was not in the carrier’s words",
        "resolved": lambda: f"Resolved {d.get('code', '')} by {how.get(d.get('how', ''), who)}",
    }
    return texts.get(action, lambda: action.replace("_", " ").capitalize())()


def activity(state: LoadState) -> list[dict[str, Any]]:
    return [{"at": a.at.isoformat(), "actor": a.actor, "action": a.action,
             "text": activity_text(a.action, a.actor, a.detail)} for a in reversed(state.audit)]


def followups(store: Store) -> list[dict[str, Any]]:
    """Every task on every load, open ones first, newest first inside each group."""
    rows = []
    for state in store.all():
        exc = {e.code: e for e in (state.result.exceptions if state.result else [])}
        for t in state.tasks:
            e = exc.get(t.exception_code)
            amount = next((x["customer"]["amount"] for x in line_items(state)
                           if x["kind"] == code_kind(t.exception_code) and x["customer"]), None)
            rows.append({
                "task_id": t.id, "load_id": state.load_id, "exception_code": t.exception_code,
                "ask": t.ask, "status": str(t.status), "attempts": t.attempts,
                "due": t.due.isoformat() if t.due else None,
                "contact": t.contact.model_dump(mode="json") if t.contact else None,
                "amount": amount, "message": e.message if e else None,
                "last_quote": t.confirmations[-1].quote if t.confirmations else None,
                "created_at": t.created_at.isoformat(),
            })
    rows.sort(key=lambda x: x["created_at"], reverse=True)
    rows.sort(key=lambda x: x["status"] == str(TaskStatus.RESOLVED))
    return rows


def document_text(store: Store, state: LoadState, filename: str) -> dict[str, Any] | None:
    """The file as Continuity read it: pages of numbered lines, and which field came from which line."""
    data = store.get_file(state.load_id, filename)
    doc_rec = next((d for d in state.documents if d.filename == filename), None)
    if data is None or doc_rec is None:
        return None
    try:
        parsed = parse_file(filename, data)
    except ParseError as e:
        return {"filename": filename, "error": str(e), "pages": [], "fields": []}
    fields = []
    for name, f in doc_rec.fields.items():
        ev = f.get("evidence") or {}
        fields.append({"name": name, "value": f.get("value"), "source": f.get("source"),
                       "page": ev.get("page"), "line": ev.get("line"), "quote": ev.get("quote")})
    pages = [{"number": p.number, "needs_ocr": p.needs_ocr,
              "lines": [{"number": ln.number, "text": ln.text, "confidence": round(ln.confidence, 3)}
                        for ln in p.lines]} for p in parsed.pages]
    return {"filename": filename, "doc_type": doc_rec.doc_type, "parser": parsed.parser,
            "in_scope": doc_rec.in_scope, "pages": pages, "fields": fields}
