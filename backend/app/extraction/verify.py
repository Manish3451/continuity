"""Step 5 VERIFY (the Receipt idea): a value is only kept if its own quote supports it.

    field  linehaul = 2400.0
    quote  "Linehaul rate:  $2,400.00"
             │ numbers in the quote: 2400.0  ──▶ 2400.0 is there ──▶ OK
    field  amount = 300.0, quote "Detention charge: $350.00"
             │ numbers in the quote: 350.0   ──▶ 300 is not there ──▶ REJECTED ("verify: ...")
    quote line OCR confidence 0.42 (< 0.5)   ──▶ kept, but FLAGGED  ("check: needs human check")

The quote check in extract.py proves the quote is really in the document. This step proves the
VALUE really comes from that quote, so a model can't pair a real line with an invented number.

How each kind is checked:
    money / number  a number in the quote equals the value ($, commas and ".00" don't matter)
    date            the date appears in the quote in any common format (12/14/2026, Dec 14, 2026 ...)
    time            a time in the quote (12- or 24-hour) equals the value
    bool            True needs a supporting word ("signed", "reimbursed" ...); False needs nothing
    text            most of the value's words appear in the quote (ids, phones, emails: exactly)
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any

LOW_CONFIDENCE = 0.5  # same threshold as ocr.LOW_CONFIDENCE
TEXT_OVERLAP = 0.6  # share of the value's words that must be in the quote

# words that must appear in the quote before we believe a "yes"
BOOL_WORDS = {
    "receiver_signed": ["signed", "signature", "[signature]"],
    "lumper_reimbursable": ["reimburs", "paid back", "with receipt", "refund", "covered"],
    "customer_pays_lumper": ["yes", "true", "lumper"],
}
BOOL_DEFAULT = ["yes", "true", "✓", "x"]
NEGATIONS = ["unsigned", "not signed", "not reimburs", "non-reimburs", "no lumper"]


@dataclass
class Check:
    ok: bool  # False → reject the value
    reason: str = ""  # why it was rejected
    flag: str | None = None  # kept, but a person should look ("needs human check")


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


# ---------- per kind ----------


NUMBER = re.compile(r"\d[\d,.]*\d|\d|\.\d+")


def parse_number(raw: str) -> float | None:
    """One number as written: "2,400.00" → 2400.0. Shared by extraction and verify, so they agree.

    OCR often reads a comma as a dot ("2.100.00"). With two or more separators and 2 digits after
    the last one, the last is the decimal point and the others are thousands separators.
    """
    parts = re.split(r"[.,]", raw)
    if len(parts) > 2 and len(parts[-1]) == 2 and all(len(p) == 3 for p in parts[1:-1]):
        return float("".join(parts[:-1]) + "." + parts[-1])
    try:
        return float(raw.replace(",", ""))
    except ValueError:  # "1.2.3": not a number we can trust
        return None


def numbers_in(text: str) -> list[float]:
    """All numbers in a text: "$2,400.00 after 2 hrs" → [2400.0, 2.0]."""
    return [n for n in (parse_number(m) for m in NUMBER.findall(text)) if n is not None]


def check_number(value: Any, quote: str) -> Check:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return Check(False, f"{value!r} is not a number")
    if any(abs(n - v) < 0.005 for n in numbers_in(quote)):
        return Check(True)
    return Check(False, f"{v:g} does not appear in the quote")


def date_spellings(d: date) -> list[str]:
    """Ways a date is commonly written, all lower case."""
    out = set()
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d", "%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d-%b-%Y",
                "%d %B %Y", "%m-%d-%Y", "%m.%d.%Y", "%b %d %Y", "%Y/%m/%d"):
        s = d.strftime(fmt).lower()
        out.add(s)
        out.add(re.sub(r"(?<![\d])0(\d)", r"\1", s))  # 12/04/2026 → 12/4/2026, dec 04 → dec 4
    return sorted(out)


def check_date(value: Any, quote: str) -> Check:
    if isinstance(value, datetime):
        value = value.date()
    if not isinstance(value, date):
        return Check(False, f"{value!r} is not a date")
    q = _norm(quote)
    if any(s in q for s in date_spellings(value)):
        return Check(True)
    return Check(False, f"{value.isoformat()} does not appear in the quote")


def times_in(text: str) -> list[time]:
    """All clock times: "8:00 AM", "14:00", "2:00pm" → time objects (24-hour)."""
    out = []
    for h, m, ampm in re.findall(r"(\d{1,2})[:.](\d{2})\s*([ap]\.?\s?m\.?)?", text, re.I):
        hour, minute, ampm = int(h), int(m), ampm.lower().replace(".", "").replace(" ", "")
        if ampm == "pm" and hour < 12:
            hour += 12
        if ampm == "am" and hour == 12:
            hour = 0
        if hour < 24 and minute < 60:
            out.append(time(hour, minute))
    return out


def check_time(value: Any, quote: str) -> Check:
    if isinstance(value, datetime):
        value = value.time()
    if not isinstance(value, time):
        return Check(False, f"{value!r} is not a time")
    if any(t == value.replace(second=0, microsecond=0) for t in times_in(quote)):
        return Check(True)
    return Check(False, f"{value.strftime('%H:%M')} does not appear in the quote")


def check_bool(value: Any, quote: str, name: str) -> Check:
    if not value:
        return Check(True)  # "no" is the safe default; nothing to prove
    q = _norm(quote)
    if any(w in q for w in NEGATIONS):
        return Check(False, "the quote says the opposite")
    words = BOOL_WORDS.get(name, BOOL_DEFAULT)
    if any(re.search(r"(?<![a-z])" + re.escape(w), q) for w in words):  # word start: "consignee" ≠ "sign"
        return Check(True)
    return Check(False, f"no supporting word ({', '.join(words)}) in the quote")


def _alnum(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def check_text(value: Any, quote: str, name: str) -> Check:
    v = str(value)
    if name == "load_id" or name.endswith("_id"):  # "LD-1042" == "ld 1042"
        return Check(True) if _alnum(v) in _alnum(quote) else Check(False, f"{v} is not in the quote")
    if name.endswith("phone"):
        digits = re.sub(r"\D", "", v)
        return Check(True) if digits and digits in re.sub(r"\D", "", quote) else Check(False, f"{v} not in quote")
    if name.endswith("email"):
        return Check(True) if v.lower() in quote.lower() else Check(False, f"{v} is not in the quote")
    words = [w for w in re.findall(r"[a-z0-9]+", v.lower()) if len(w) > 1 or w.isdigit()]
    if not words:
        return Check(True)
    quote_words = set(re.findall(r"[a-z0-9]+", quote.lower()))
    joined = _alnum(quote)  # OCR sometimes eats spaces: "DallasTX"
    hits = sum(w in quote_words or w in joined for w in words)
    if hits / len(words) >= TEXT_OVERLAP:
        return Check(True)
    return Check(False, f"only {hits}/{len(words)} words of {v!r} are in the quote")


# ---------- the entry point ----------


def verify_field(kind: str, value: Any, quote: str | None, confidence: float = 1.0, name: str = "") -> Check:
    """Is `value` supported by `quote`? kind: money | number | date | time | bool | text.

    confidence = the OCR confidence of the quoted line (1.0 for native text).
    """
    if value is None:
        return Check(True)  # nothing claimed, nothing to prove
    if not quote or not quote.strip():
        return Check(False, "no quote")
    if kind in ("money", "number"):
        result = check_number(value, quote)
    elif kind == "date":
        result = check_date(value, quote)
    elif kind == "time":
        result = check_time(value, quote)
    elif kind == "bool":
        result = check_bool(value, quote, name)
    else:
        result = check_text(value, quote, name)
    if result.ok and confidence < LOW_CONFIDENCE:
        result.flag = f"OCR confidence {confidence:.2f} on the quoted line, needs human check"
    return result
