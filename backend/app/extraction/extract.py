"""Step 4 EXTRACT: ParsedDoc + document type ──▶ RateCon / POD / ... with evidence for every value.

    extract(doc, "pod", mode="rules+llm")
      1. label rules   "Time in: 08:00"  ──▶ arrived_at = 08:00   (free, exact, only known layouts)
      2. LLM           fills ONLY the fields the rules missed, returning {value, quote}
      3. quote check   the quote must really be in the document, else the value is thrown away
      3b. verify       the value must be supported by its quote (verify.py), else "verify:" error;
                       a quote from a low-confidence OCR line is kept but flagged "check:"
      4. build         the values become a models.py object (RateCon, POD, ...) or an error

Every value carries Evidence(page, line, quote): a billing person (or the verify step) can
always see exactly where a number came from. That is the Receipt idea: no claim without proof.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import Any

from pydantic import BaseModel, ValidationError

from app.extraction.chunking import chunk_text
from app.extraction.clients import ClientError, LLMClient, parse_json
from app.extraction.parsed import ParsedDoc
from app.extraction.verify import parse_number, verify_field
from app.models import POD, DetentionReceipt, LoadRecord, LumperReceipt, RateCon


class Evidence(BaseModel):
    page: int
    line: int
    quote: str


class FieldValue(BaseModel):
    value: Any
    evidence: Evidence | None
    source: str  # "rules", "llm" or "table"


# ---------- turning text into typed values ----------

_MONEY = re.compile(r"\$?\s*(\d[\d,.]*\d|\d)")
_NONE_WORDS = {"none", "n/a", "na", "no", "nil", "-", "--", "no exceptions", "clean", ""}


def to_money(s: str) -> float | None:
    m = _MONEY.search(s)
    return parse_number(m.group(1)) if m else None


def to_int(s: str) -> int | None:
    m = re.search(r"\d+", s)
    return int(m.group()) if m else None


def to_date(s: str) -> date | None:
    s = s.strip()
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d", "%b %d, %Y", "%B %d, %Y", "%d %b %Y"):
        for piece in (s, s.split()[0] if s else s, " ".join(s.split()[:3])):
            try:
                return datetime.strptime(piece.strip(" ,"), fmt).date()
            except ValueError:
                continue
    return None


def to_time(s: str) -> time | None:
    m = re.search(r"(\d{1,2}):(\d{2})\s*([ap]\.?m\.?)?", s, re.I)
    if not m:
        return None
    h, mins, ampm = int(m.group(1)), int(m.group(2)), (m.group(3) or "").lower().replace(".", "")
    if ampm == "pm" and h < 12:
        h += 12
    if ampm == "am" and h == 12:
        h = 0
    return time(h, mins) if h < 24 and mins < 60 else None


def to_text(s: str) -> str | None:
    s = s.strip()
    return None if s.lower() in _NONE_WORDS else s


def to_signed(s: str) -> bool:
    s = s.strip().lower()
    return bool(s) and not set(s) <= set("_ .-") and not any(w in s for w in ("unsigned", "not signed", "no "))


def to_reimbursable(s: str) -> bool:
    s = s.lower()
    return not any(w in s for w in ("not reimburs", "no lumper", "non-reimburs")) and (
        "reimburs" in s or "yes" in s or "with receipt" in s)


def to_rate_per_hour(s: str) -> float | None:
    m = re.search(r"\$\s*(\d[\d,]*(?:\.\d+)?)\s*(?:/\s*h(?:r|our)?|per\s+h(?:r|our))", s, re.I)
    return float(m.group(1).replace(",", "")) if m else None


def to_free_hours(s: str) -> float | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:hrs?|hours?)\s*free|after\s+(\d+(?:\.\d+)?)\s*(?:hrs?|hours?)", s, re.I)
    return float(m.group(1) or m.group(2)) if m else None


def to_cap(s: str) -> float | None:
    m = re.search(r"(?:max(?:imum)?|up to|cap(?:ped)?(?: at)?)\s*\$?\s*(\d[\d,]*(?:\.\d+)?)", s, re.I)
    return float(m.group(1).replace(",", "")) if m else None


_PHONE = re.compile(r"\(?\d{3}\)?[\s.-]?\d{3}[\s.-]\d{4}")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def to_phone(s: str) -> str | None:
    m = _PHONE.search(s)
    return m.group().strip() if m else None


def to_email(s: str) -> str | None:
    m = _EMAIL.search(s)
    return m.group() if m else None


def to_contact_name(s: str) -> str | None:
    """The name before the phone number / email on a contact line: "Chris Malone  (555) 010-4477  ..." """
    name = re.split(r"[\d(@,]", s, maxsplit=1)[0].strip(" -:")
    return name or None


def to_load_id(s: str) -> str | None:
    m = re.search(r"[A-Z]{1,4}-?\d{3,}", s.upper())
    return m.group() if m else None


# ---------- what to look for, per document type ----------


@dataclass
class FieldSpec:
    name: str
    labels: list[str]  # regexes for the label before the value, e.g. r"time in"
    parse: Callable[[str], Any]
    description: str  # what the LLM is told
    kind: str = "text"  # text | money | number | date | time | bool


SPECS: dict[str, list[FieldSpec]] = {
    "rate_confirmation": [
        FieldSpec("load_id", [r"load\s*#", r"load number"], to_load_id, "load / order number"),
        FieldSpec("carrier_name", [r"carrier"], to_text, "trucking company hauling the load"),
        FieldSpec("linehaul", [r"linehaul(?: rate)?", r"line haul"], to_money, "agreed freight rate in USD", "money"),
        FieldSpec("detention_rate_per_hour", [r"detention"], to_rate_per_hour, "detention pay per hour", "money"),
        FieldSpec("detention_free_hours", [r"detention"], to_free_hours, "free waiting hours before detention",
                  "number"),
        FieldSpec("lumper_reimbursable", [r"lumper"], to_reimbursable, "does the broker reimburse lumper fees",
                  "bool"),
        FieldSpec("lumper_max", [r"lumper"], to_cap, "maximum lumper reimbursement in USD, if stated", "money"),
        FieldSpec("dispatcher_name", [r"dispatcher", r"dispatch contact"], to_contact_name,
                  "carrier dispatcher / contact person name"),
        FieldSpec("dispatcher_phone", [r"dispatcher", r"dispatch contact"], to_phone,
                  "carrier dispatcher phone number, as written"),
        FieldSpec("dispatcher_email", [r"dispatcher", r"dispatch contact"], to_email, "carrier dispatcher email"),
    ],
    "pod": [
        FieldSpec("load_id", [r"load\s*#", r"load number"], to_load_id, "load / order number"),
        FieldSpec("delivery_date", [r"delivered", r"delivery date"], to_date, "date delivered", "date"),
        FieldSpec("arrived_at", [r"time in", r"in time"], to_time, "time the truck arrived at the receiver", "time"),
        FieldSpec("departed_at", [r"time out", r"out time"], to_time, "time the truck left the receiver", "time"),
        FieldSpec("pieces_expected", [r"pieces(?!\s+received)"], to_int, "number of pieces / cartons shipped",
                  "number"),
        FieldSpec("pieces_delivered", [r"pieces received"], to_int, "number of pieces received", "number"),
        FieldSpec("osd_notes", [r"exceptions(?: \(os&d\))?", r"os&d"], to_text,
                  "over/short/damaged remarks written at delivery; null if none"),
        FieldSpec("receiver_signed", [r"receiver signature", r"signature"], to_signed,
                  "did the receiver sign the POD", "bool"),
    ],
    "lumper_receipt": [
        FieldSpec("load_id", [r"reference / load #", r"load\s*#", r"reference"], to_load_id, "load / order number"),
        FieldSpec("amount", [r"amount paid", r"amount", r"total"], to_money, "amount paid in USD", "money"),
        FieldSpec("date", [r"date"], to_date, "receipt date", "date"),
        FieldSpec("facility", [r"facility", r"warehouse"], to_text, "warehouse / facility name"),
    ],
    "detention_receipt": [
        FieldSpec("load_id", [r"load\s*#", r"load number"], to_load_id, "load / order number"),
        FieldSpec("amount", [r"detention charge", r"amount"], to_money, "detention amount claimed in USD", "money"),
        FieldSpec("hours_claimed", [r"hours at receiver", r"hours"], to_money, "hours claimed", "number"),
    ],
}

MODELS: dict[str, type[BaseModel]] = {
    "rate_confirmation": RateCon, "pod": POD, "lumper_receipt": LumperReceipt, "detention_receipt": DetentionReceipt,
}


@dataclass
class Extraction:
    filename: str
    doc_type: str
    fields: dict[str, FieldValue] = field(default_factory=dict)
    records: list[BaseModel] = field(default_factory=list)  # RateCon / POD / ... / LoadRecord rows
    errors: list[str] = field(default_factory=list)
    cost_usd: float = 0.0


# ---------- 1. label rules ----------


def rules_extract(doc: ParsedDoc, specs: list[FieldSpec]) -> dict[str, FieldValue]:
    """For each field, find the first line that starts with one of its labels and parse the rest."""
    found: dict[str, FieldValue] = {}
    for spec in specs:
        for page in doc.pages:
            for line in page.lines:
                for label in spec.labels:
                    m = re.match(rf"\s*{label}\s*(?:[:#]|\s{{2,}})\s*(.*)$", line.text, re.I)
                    if not m:
                        continue
                    value = spec.parse(m.group(1))
                    if value is None and spec.kind != "text":
                        continue
                    found[spec.name] = FieldValue(
                        value=value, source="rules",
                        evidence=Evidence(page=line.page, line=line.number, quote=line.text.strip()))
                    break
                if spec.name in found:
                    break
            if spec.name in found:
                break
    return found


# ---------- 3. the quote check ----------


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def locate(doc: ParsedDoc, quote: str) -> Evidence | None:
    """Find the quote in the document. None = the model invented it (or paraphrased): reject."""
    q = _norm(quote)
    if not q:
        return None
    for page in doc.pages:
        for line in page.lines:
            if q in _norm(line.text):
                return Evidence(page=line.page, line=line.number, quote=line.text.strip())
    # a quote spanning lines: match against the page text, report its first line
    for page in doc.pages:
        if q in _norm(page.text):
            first = next((ln for ln in page.lines if _norm(ln.text) and _norm(ln.text) in q), page.lines[0])
            return Evidence(page=page.number, line=first.number, quote=quote.strip())
    return None


# ---------- 2. LLM for the fields the rules missed ----------

LLM_PROMPT = """You extract fields from a freight document ({doc_type}).

For each field, return the value AND the exact text you read it from (copy it character for
character from the document, a short phrase or the whole line). If a field is not in the
document, return null for it. Do not guess.

Value formats: money and numbers as plain numbers (2400.0), dates as YYYY-MM-DD, times as HH:MM
(24-hour), yes/no fields as true/false, text as a short string.

Fields:
{fields}

Reply with JSON only, shaped like:
{{"fields": {{"<field name>": {{"value": <value>, "quote": "<exact text>"}} or null}}}}

Document:
<<<
{text}
>>>"""


def _coerce(spec: FieldSpec, raw: Any) -> Any:
    if raw is None:
        return None
    if spec.kind == "bool":
        return raw if isinstance(raw, bool) else str(raw).strip().lower() in ("true", "yes", "1")
    if spec.kind == "text":
        return to_text(str(raw))
    if spec.kind in ("money", "number"):
        return raw if isinstance(raw, int | float) and not isinstance(raw, bool) else to_money(str(raw))
    if spec.kind == "date":
        return to_date(str(raw))
    if spec.kind == "time":
        return to_time(str(raw))
    return raw


def llm_extract(doc: ParsedDoc, doc_type: str, specs: list[FieldSpec], client: LLMClient,
                errors: list[str]) -> tuple[dict[str, FieldValue], float]:
    fields_txt = "\n".join(f"- {s.name} ({s.kind}): {s.description}" for s in specs)
    found: dict[str, FieldValue] = {}
    cost = 0.0
    for chunk in chunk_text(doc.text):  # text path; small documents are a single chunk
        r = client.chat([{"role": "user", "content": LLM_PROMPT.format(
            doc_type=doc_type, fields=fields_txt, text=chunk)}], max_tokens=800, json_mode=True)
        cost += r.cost_usd
        data = parse_json(r.content).get("fields") or {}
        for spec in specs:
            item = data.get(spec.name)
            if spec.name in found or not isinstance(item, dict):
                continue
            quote = str(item.get("quote") or "")
            evidence = locate(doc, quote)
            if evidence is None:
                errors.append(f"{spec.name}: LLM quote not found in document, value rejected ({quote[:60]!r})")
                continue
            found[spec.name] = FieldValue(value=_coerce(spec, item.get("value")), evidence=evidence, source="llm")
    return found, cost


# ---------- tables (load CSV / Excel): deterministic by column name ----------

COLUMNS = {
    "load_id": ["load_id", "load #", "load", "load number", "load no"],
    "customer": ["customer", "customer name", "shipper"],
    "status": ["status", "load status"],
    "delivery_date": ["delivery_date", "delivery date", "delivered"],
    "carrier_linehaul": ["carrier_linehaul", "carrier pay", "carrier rate", "carrier linehaul"],
    "customer_linehaul": ["customer_linehaul", "customer rate", "revenue", "customer linehaul"],
    "customer_detention_free_hours": ["customer_detention_free_hours", "detention free hours"],
    "customer_detention_rate_per_hour": ["customer_detention_rate_per_hour", "detention rate"],
    "customer_pays_lumper": ["customer_pays_lumper", "customer pays lumper"],
}


def table_extract(doc: ParsedDoc, ex: Extraction) -> None:
    for table in doc.tables:
        if not table.rows:
            continue
        header = [h.strip().lower() for h in table.rows[0]]
        index = {name: next((header.index(a) for a in aliases if a in header), None)
                 for name, aliases in COLUMNS.items()}
        if index["load_id"] is None:
            ex.errors.append("table has no load id column")
            continue
        for n, row in enumerate(table.rows[1:], start=1):
            values: dict[str, Any] = {}
            for name, i in index.items():
                if i is not None and i < len(row) and row[i].strip():
                    values[name] = row[i].strip()
            if "customer_pays_lumper" in values:
                values["customer_pays_lumper"] = values["customer_pays_lumper"].lower() in ("yes", "true", "y", "1")
            if "delivery_date" in values:
                values["delivery_date"] = to_date(values["delivery_date"])
            try:
                ex.records.append(LoadRecord(**values))
            except ValidationError as e:
                ex.errors.append(f"row {n}: {_short(e)}")
        ex.fields["rows"] = FieldValue(value=len(table.rows) - 1, evidence=None, source="table")


def _short(e: ValidationError) -> str:
    return "; ".join(f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors())


# ---------- 3b. verify every value against its own quote ----------


def line_confidence(doc: ParsedDoc, ev: Evidence) -> float:
    for page in doc.pages:
        if page.number == ev.page:
            for line in page.lines:
                if line.number == ev.line:
                    return line.confidence
    return 1.0


def verify_fields(doc: ParsedDoc, specs: list[FieldSpec], ex: Extraction) -> None:
    """Drop values their quote doesn't support ("verify:"), flag weak OCR quotes ("check:")."""
    for spec in specs:
        fv = ex.fields.get(spec.name)
        if fv is None or fv.evidence is None:
            continue
        check = verify_field(spec.kind, fv.value, fv.evidence.quote,
                             line_confidence(doc, fv.evidence), spec.name)
        if not check.ok:
            del ex.fields[spec.name]
            ex.errors.append(f"verify: {spec.name} = {fv.value!r} rejected ({fv.source}): {check.reason}")
        elif check.flag:
            ex.errors.append(f"check: {spec.name}: {check.flag}")


# ---------- 4. build the model object ----------


def build(doc_type: str, fields: dict[str, FieldValue]) -> tuple[BaseModel | None, list[str]]:
    values = {k: v.value for k, v in fields.items() if v.value is not None}
    if doc_type == "pod":  # times only mean something on the delivery date
        d = values.get("delivery_date")
        for key in ("arrived_at", "departed_at"):
            t = values.get(key)
            values[key] = datetime.combine(d, t) if isinstance(t, time) and isinstance(d, date) else None
        values.setdefault("receiver_signed", False)
    try:
        return MODELS[doc_type](**values), []
    except ValidationError as e:
        return None, [f"cannot build {doc_type}: {_short(e)}"]


def extract(doc: ParsedDoc, doc_type: str, mode: str = "rules+llm", client: LLMClient | None = None) -> Extraction:
    """mode: "rules" (free), "llm" (LLM only, for comparison) or "rules+llm" (LLM fills the gaps)."""
    ex = Extraction(filename=doc.filename, doc_type=doc_type)
    if doc_type == "load_csv":
        table_extract(doc, ex)
        return ex
    specs = SPECS.get(doc_type)
    if specs is None:
        ex.errors.append(f"no extractor for document type {doc_type!r}")
        return ex
    if mode in ("rules", "rules+llm"):
        ex.fields.update(rules_extract(doc, specs))
    missing = [s for s in specs if s.name not in ex.fields]
    if mode in ("llm", "rules+llm") and missing:
        try:
            got, ex.cost_usd = llm_extract(doc, doc_type, missing, client or LLMClient(), ex.errors)
            ex.fields.update(got)
        except ClientError as e:
            ex.errors.append(f"LLM extraction failed: {e}")
    verify_fields(doc, specs, ex)
    record, errors = build(doc_type, ex.fields)
    ex.errors += errors
    if record is not None:
        ex.records.append(record)
    return ex
