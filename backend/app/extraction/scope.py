"""Step 2 SCOPE: is this file a freight document we should process, and which type?

    classify_scope(doc)
      ├─ Jev: one request, two questions  ── ok ──▶ result
      │     in_scope (noul, 0..1)  +  doc_type (choice)
      │                              ── error ──▶ LLM, same two questions ── ok ──▶ result
      │                                                                    ── error ──▶ keep the file, flag it
      └─ keep = in_scope >= 0.15   (drop ONLY when clearly out of scope: losing a real POD
                                    costs far more than a human glancing at junk)

keyword_scope() is the free baseline we compare the models against.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from app.extraction.clients import BudgetExceeded, ClientError, JevClient, LLMClient, parse_json
from app.extraction.parsed import ParsedDoc

DROP_BELOW = 0.15
MAX_STATE_CHARS = 40_000  # ~10k tokens: plenty to recognise a document, well under Jev's 32k/question

SCOPE_QUESTION = (
    "Is this a freight-brokerage document needed to bill or pay for a truck load? In scope: rate "
    "confirmation, bill of lading or proof of delivery (POD), lumper receipt, detention invoice or "
    "claim, carrier invoice, or a load list exported from a transportation management system (TMS)."
)

DOC_TYPES = {
    "rate_confirmation": "Broker-carrier agreement for one load: carrier, rate, pickup and delivery, accessorial terms",
    "pod": "Bill of lading or proof of delivery: consignee, pieces, delivery date or times, receiver signature",
    "lumper_receipt": "Receipt for paying warehouse workers to unload a truck",
    "detention_receipt": "Carrier claim or invoice for waiting time (detention) at a shipper or receiver",
    "load_csv": "Table of loads exported from a TMS: load ids, customers, status, rates",
    "other": "Anything else",
}


class ScopeResult(BaseModel):
    in_scope: float  # probability 0..1 that this is a freight document
    keep: bool
    doc_type: str
    doc_type_confidence: float | None = None
    classifier: str  # "jev", "llm", "keyword" or "none"
    cost_usd: float = 0.0
    notes: list[str] = Field(default_factory=list)


def _state(doc: ParsedDoc) -> str:
    return f"File name: {doc.filename}\n\n{doc.text[:MAX_STATE_CHARS]}"


# ---------- free baseline ----------

KEYWORDS = {
    "rate_confirmation": ["rate confirmation", "rate con", "linehaul", "carrier agrees"],
    "pod": ["proof of delivery", "bill of lading", "consignee", "receiver signature", "os&d"],
    "lumper_receipt": ["lumper"],
    "detention_receipt": ["detention"],
    "load_csv": ["load_id", "customer_linehaul", "carrier_linehaul"],
}


def _keyword_hits(doc: ParsedDoc) -> dict[str, int]:
    text = (doc.filename + "\n" + doc.text).lower()
    return {t: sum(len(re.findall(re.escape(k), text)) for k in kws) for t, kws in KEYWORDS.items()}


def keyword_scope(doc: ParsedDoc) -> ScopeResult:
    hits = _keyword_hits(doc)
    total = sum(hits.values())
    best = max(hits, key=hits.get) if total else "other"
    prob = min(1.0, total / 3)  # 3+ freight terms = surely in scope
    return ScopeResult(in_scope=prob, keep=prob >= DROP_BELOW, doc_type=best, classifier="keyword")


def keyword_sure(doc: ParsedDoc) -> bool:
    """3+ freight terms, and the winning type has at least twice the hits of the runner-up."""
    first, second = (sorted(_keyword_hits(doc).values(), reverse=True) + [0, 0])[:2]
    return first + second >= 3 and first >= 2 * second


def upload_scope(doc: ParsedDoc, use_llm: bool, llm: LLMClient | None = None) -> ScopeResult:
    """What an upload uses. Free keywords when they are sure; else, if the LLM is on, ask it.

        keyword_sure? ──yes──▶ keyword answer ($0)
             │ no
             ▼
        use_llm? ──no──▶ keyword answer (may be wrong on unfamiliar wording)
             │ yes
             ▼
        llm_scope (about $0.0001); on any error fall back to the keyword answer, with a note
    """
    kw = keyword_scope(doc)
    if not use_llm or keyword_sure(doc):
        return kw
    problem = ""
    for _ in range(2):  # hosted models vary even at temperature 0: one retry on a broken answer
        try:
            r = llm_scope(doc, llm)
        except BudgetExceeded:
            raise
        except ClientError as e:
            problem = str(e)
            continue
        if r.keep and r.doc_type == "other":  # "in scope, but no freight type" contradicts itself
            problem = f"llm said in scope ({r.in_scope:.2f}) but type other"
            continue
        return r
    kw.notes.append(f"llm scope failed twice, used keywords: {problem}")
    return kw


# ---------- Jev ----------


def jev_scope(doc: ParsedDoc, client: JevClient | None = None) -> ScopeResult:
    client = client or JevClient()
    r = client.ask(_state(doc), {
        "in_scope": {"type": "noul", "instructions": SCOPE_QUESTION},
        "doc_type": {"type": "choice", "instructions": "Which kind of document is this?", "criteria": DOC_TYPES},
    })
    try:
        prob = float(r.answers["in_scope"]["noul"])
        dt = r.answers["doc_type"]
        doc_type, conf = str(dt["choice"]), float(dt["confidence"])
    except (KeyError, TypeError, ValueError) as e:
        raise ClientError(f"Jev answer missing fields: {r.answers}") from e
    return ScopeResult(in_scope=prob, keep=prob >= DROP_BELOW, doc_type=doc_type,
                       doc_type_confidence=conf, classifier="jev", cost_usd=r.cost_usd)


# ---------- LLM fallback ----------

LLM_PROMPT = """{question}

Also say which kind of document it is, choosing one of:
{types}

If the document is in scope, doc_type must be one of the freight types above. Use "other" only for a
document that is out of scope. A "SYNTHETIC SAMPLE" stamp does not change the answer. Fill all three fields.

Reply with JSON only:
{{"in_scope_probability": <number 0 to 1>, "doc_type": "<one of the names above>",
  "doc_type_confidence": <number 0 to 1>}}

Document:
<<<
{state}
>>>"""


def llm_scope(doc: ParsedDoc, client: LLMClient | None = None) -> ScopeResult:
    client = client or LLMClient()
    types = "\n".join(f"- {k}: {v}" for k, v in DOC_TYPES.items())
    r = client.chat([{"role": "user", "content": LLM_PROMPT.format(
        question=SCOPE_QUESTION, types=types, state=_state(doc))}], max_tokens=100, json_mode=True)
    data = parse_json(r.content)
    try:
        prob = max(0.0, min(1.0, float(data["in_scope_probability"])))
        doc_type = str(data.get("doc_type", "other"))
        conf = data.get("doc_type_confidence")
    except (KeyError, TypeError, ValueError) as e:
        raise ClientError(f"LLM answer missing fields: {data}") from e
    if doc_type not in DOC_TYPES:
        doc_type = "other"
    return ScopeResult(in_scope=prob, keep=prob >= DROP_BELOW, doc_type=doc_type,
                       doc_type_confidence=float(conf) if conf is not None else None,
                       classifier="llm", cost_usd=r.cost_usd)


# ---------- the cascade ----------


def classify_scope(doc: ParsedDoc, jev: JevClient | None = None, llm: LLMClient | None = None) -> ScopeResult:
    notes = []
    for name, step in (("jev", lambda: jev_scope(doc, jev)), ("llm", lambda: llm_scope(doc, llm))):
        try:
            result = step()
            result.notes = notes
            return result
        except ClientError as e:
            notes.append(f"{name} failed: {e}")
    # Both models failed: never drop a file because a service was down.
    return ScopeResult(in_scope=1.0, keep=True, doc_type="other", classifier="none",
                       notes=notes + ["kept for human review: no classifier available"])
