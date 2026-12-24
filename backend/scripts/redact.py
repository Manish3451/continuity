"""Make redacted copies of REAL freight documents, so they can be used for evals safely.

    uv run python -m scripts.redact ../private_docs/raw ../private_docs/redacted

    private_docs/raw/                         private_docs/redacted/
      rate_con.pdf  (has text)   ── text ──▶    rate_con.pdf        new text PDF, "REDACTED COPY"
      pod_scan.jpg  (a photo)    ── OCR  ──▶    pod_scan.jpg        same picture, black boxes
      loads.csv                  ── cells ─▶    loads.csv           same columns, cells replaced
                                                REDACTION_MAP.private.json   original → placeholder
                                                                             (NEVER commit this)

What is replaced (with a stable placeholder: the same input string always gets the same one):
    phone numbers        (555) 010-4477              → (555) 000-0001
    emails               dispatch@prairie.example    → person1@redacted.example
    people after labels  Dispatcher: Chris Malone    → Dispatcher: Person A
    companies after      Carrier: Prairie Line LLC   → Carrier: Carrier A
      labels, or any     ... Sample Freight LLC ...  → ... Company A ...
      "... LLC / Inc"
    street addresses     1200 Commerce St, Suite 4   → [ADDRESS 1]
    city, state, zip     Dallas, TX 75201            → [CITY 1]

What is KEPT, because the rules need it: money ($2,400.00), dates, times, load ids (LD-1042),
piece counts, hours. Only the patterns above are touched, and none of them match those.

How it works, two passes over ALL files together (so "Carrier A" means the same company in
the rate con, the POD and the csv):
    pass 1  find()     read every line, collect sensitive strings into the Redactor's map
    pass 2  apply()    replace every known string everywhere, longest first

No paid call can happen here: VLM and LLM are switched off before any file is read.
Redaction is pattern based, so it can miss things. ALWAYS look at every output file
before you use or share it.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

MAP_NAME = "REDACTION_MAP.private.json"
STAMP = "REDACTED COPY - names, phones, emails and addresses replaced"
SUPPORTED = {".pdf", ".png", ".jpg", ".jpeg", ".csv", ".txt"}

# ---------- patterns ----------

# A phone needs separators between the groups, so a 10-digit load number is NOT a phone.
PHONE = re.compile(r"(?<![\d$/.,])(?:\+?1[\s.-])?\(?\b\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}\b")
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
STREET_SUFFIX = (r"St|Street|Ave|Avenue|Rd|Road|Blvd|Boulevard|Dr|Drive|Ln|Lane|Hwy|Highway|Way|Pkwy|Parkway"
                 r"|Ct|Court|Pl|Place|Trl|Trail|Cir|Circle|Pike|Fwy|Freeway")
STREET = re.compile(rf"\b\d{{1,6}}\s+(?:[NSEW]\.?\s+)?(?:[A-Z0-9][\w.'-]*\s+){{1,4}}(?:{STREET_SUFFIX})\b\.?"
                    r"(?:,?\s*(?:Suite|Ste\.?|Unit|Bldg|#)\s*[\w-]+)?")
STATES = ("AL|AK|AZ|AR|CA|CO|CT|DE|DC|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ"
          "|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY")
ZIP = r"\d{5}(?:-\d{4})?"
# "Dallas, TX" or "Dallas TX 75201" (a comma OR a zip, so "Load ID" is not a city in Idaho)
CITY = re.compile(rf"\b[A-Z][a-z]+(?:\s[A-Z][a-z]+){{0,2}}(?:,\s*(?:{STATES})\b(?:\s+{ZIP})?|\s+(?:{STATES})\s+{ZIP})")

# label → role. A role becomes the placeholder's first word ("Carrier A").
COMPANY_LABELS = {
    "carrier": "Carrier", "carrier name": "Carrier", "hauler": "Carrier", "motor carrier": "Carrier",
    "broker": "Broker", "shipper": "Shipper", "consignee": "Consignee", "receiver": "Consignee",
    "customer": "Customer", "bill to": "Customer", "facility": "Facility", "remit to": "Company",
    "pay to": "Company",
    # stops: these usually name the shipper or receiver and their town
    "pickup": "Location", "pick up": "Location", "delivery": "Location", "origin": "Location",
    "destination": "Location", "ship from": "Location", "ship to": "Location", "deliver to": "Location",
}
PERSON_LABELS = ["dispatcher", "dispatch contact", "driver", "driver name", "receiver signature",
                 "received by", "signed by", "shipper signature", "consignee signature", "contact",
                 "printed name", "signature"]
PHONE_LABELS = ["phone", "tel", "cell", "fax", "mobile"]
ID_LABELS = ["mc", "mc #", "mc number", "dot", "dot #", "usdot", "dot number"]  # carrier ids are public, but identify


def _label_re(labels) -> str:
    return "|".join(re.escape(x).replace(r"\ ", r"\s+") for x in sorted(labels, key=len, reverse=True))


# value = text after "Label:" up to a column gap (2+ spaces), " (", " |", a tab or the end of the line
_VALUE = r"\s*(?P<value>[^\s|\t][^|\t]*?)(?=\s{2,}|\s\(|\s\||\t|$)"
COMPANY_FIELD = re.compile(rf"(?im)\b(?P<label>{_label_re(COMPANY_LABELS)})\s*:{_VALUE}")
PERSON_FIELD = re.compile(rf"(?im)\b(?P<label>{_label_re(PERSON_LABELS)})\s*:{_VALUE}")
SIGNED_BY = re.compile(rf"(?im)\b(?P<label>signed\s+by)\s+(?![:\s]){_VALUE}")
PHONE_FIELD = re.compile(rf"(?im)\b(?:{_label_re(PHONE_LABELS)})\s*#?\s*:\s*(?P<value>\+?\d[\d\s().-]{{6,}}\d)")
ID_FIELD = re.compile(rf"(?im)\b(?:{_label_re(ID_LABELS)})\s*[:#]?\s*(?P<value>\d{{5,8}})\b")
# a company without a label: up to 5 capitalised words (no digits, so LD-1042 stays) ending in LLC / Inc ...
COMPANY_SUFFIX = re.compile(r"\b(?:[A-Z][A-Za-z&'.-]*\s+){1,5}(?:LLC|L\.L\.C\.|Inc\.?|Corp\.?|Co\.|Ltd\.?|LP)(?![\w])")

KEEP_START = re.compile(r"\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{2}-\d{2}|\$\s?\d|\b\d{1,2}:\d{2}")
DATE_LIKE = re.compile(r"(?i)^(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d|^\d")
ROLES = "Person|Company|Carrier|Broker|Shipper|Consignee|Customer|Facility|Location"
ROLE_PLACEHOLDER = re.compile(rf"^(?:{ROLES}) [A-Z]{{1,3}}$")  # "Carrier A": already redacted
EMPTY_VALUES = {"n/a", "na", "none", "yes", "no", "signed", "unsigned", "x", "tbd", "see attached"}
TAGS = {"address": "ADDRESS", "city": "CITY", "id": "MC/DOT"}  # kinds shown as "[ADDRESS 1]"


def norm(s: str) -> str:
    """The same string, whatever its spaces or capitals ("Dallas, TX" = "Dallas,TX" = "DALLAS, TX")."""
    return re.sub(r"\s+", "", s).lower()


def _pattern(key: str) -> str:
    """Regex for one known string: any spacing inside it (OCR adds and drops spaces), word edges only.

    "Dallas, TX" also matches "Dallas,TX" and "DallasTX". Full names and companies match in any
    case ("PRAIRIE LINE"); a single first or last name must match its capitals exactly, so
    "Will" the name does not hide "will" the verb.
    """
    body, prev, gap = "", "", False
    for c in key:
        if c.isspace():
            gap = True
            continue
        if prev:  # between two digits: keep the key's own spacing, so "555 010 4477" is not "5550104477"
            body += ("[ \\t]+" if gap else "") if prev.isdigit() and c.isdigit() else "[ \\t]*"
        body += re.escape(c)
        prev, gap = c, False
    if " " in key or "@" in key or any(c.isdigit() for c in key):
        body = f"(?i:{body})"
    # word edges, but only where the key itself starts/ends with a letter or digit ("(555)" may touch a name)
    # (letters may touch digits: OCR reads "Memphis TN  12/13" as "Memphis TN12/13")
    edge = {True: r"[A-Za-z_@]", False: r"\d"}
    before = rf"(?<!{edge[key[:1].isalpha()]})" if key[:1].isalnum() else ""
    after = rf"(?!{edge[key[-1:].isalpha()]})" if key[-1:].isalnum() else ""
    return before + body + after


def _letters(n: int) -> str:
    """0 → A, 25 → Z, 26 → AA (like spreadsheet columns)."""
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


# ---------- the redactor: one map for a whole folder ----------


@dataclass
class Redactor:
    mapping: dict[str, str] = field(default_factory=dict)  # original → placeholder
    by_norm: dict[str, str] = field(default_factory=dict)  # norm(original) → placeholder
    kinds: dict[str, str] = field(default_factory=dict)  # original → kind ("phone", "Carrier", ...)
    counters: dict[str, int] = field(default_factory=dict)
    _cache: tuple[int, re.Pattern] | None = field(default=None, repr=False)

    def placeholder(self, original: str, kind: str) -> str:
        """The stable placeholder for this string (made the first time it is seen)."""
        original = original.strip()
        if norm(original) in self.by_norm:  # seen before, maybe with other spacing: same placeholder
            p = self.by_norm[norm(original)]
            self.mapping.setdefault(original, p)
            self.kinds.setdefault(original, kind)
            return p
        n = self.counters.get(kind, 0)
        self.counters[kind] = n + 1
        if kind == "phone":
            p = f"(555) 000-{n + 1:04d}"  # 555-0xxx numbers are reserved for fiction
        elif kind == "email":
            p = f"person{n + 1}@redacted.example"
        elif kind in TAGS:
            p = f"[{TAGS[kind]} {n + 1}]"
        else:  # a role: Carrier, Broker, Person, ...
            p = f"{kind} {_letters(n)}"
        self.mapping[original], self.kinds[original], self.by_norm[norm(original)] = p, kind, p
        return p

    # ----- pass 1 -----

    def _value(self, value: str) -> str:
        """Clean a label's value; "" if there is nothing to hide.

        OCR can glue the next column on ("Chris Malone(555) 010-4477"), so the value is cut at
        "(" or "[" and at any placeholder already put in (the phone was replaced first).
        """
        v = re.split(r"[(\[]", value)[0]
        v = KEEP_START.split(v)[0]  # a date, time or amount glued on is not part of the name
        for ph in set(self.mapping.values()):
            i = v.find(ph)
            if i == 0:
                return ""
            if i > 0:
                v = v[:i]
        v = v.strip(" .,;:")
        if not re.search(r"[A-Za-z]", v) or v.lower() in EMPTY_VALUES or v in self.mapping.values() \
                or DATE_LIKE.match(v) or ROLE_PLACEHOLDER.match(v):
            return ""
        return v

    def find(self, text: str) -> None:
        """Pass 1a: phones, emails, addresses, and every value after a known label."""
        for rx, kind in ((EMAIL, "email"), (PHONE, "phone"), (STREET, "address"), (CITY, "city")):
            for m in rx.finditer(text):
                self.placeholder(m.group(0), kind)
        for m in PHONE_FIELD.finditer(text):
            self.placeholder(m.group("value"), "phone")
        for m in ID_FIELD.finditer(text):
            self.placeholder(m.group("value"), "id")
        clean = self.apply(text)  # so a label value no longer contains the phone or email
        for m in COMPANY_FIELD.finditer(clean):
            if v := self._value(m.group("value")):
                self.placeholder(v, COMPANY_LABELS[re.sub(r"\s+", " ", m.group("label").lower())])
        for rx in (PERSON_FIELD, SIGNED_BY):
            for m in rx.finditer(clean):
                if v := self._value(m.group("value")):
                    self.add_person(v)

    def find_loose(self, text: str) -> None:
        """Pass 1b, after 1a on ALL files: company names with no label ("... Sample Freight LLC ...")."""
        for m in COMPANY_SUFFIX.finditer(self.apply(text)):
            if v := self._value(m.group(0)):
                self.placeholder(v, "Company")

    def add_person(self, name: str) -> str:
        """A person's full name, plus each first/last name on its own ("Hi Chris" leaks too)."""
        p = self.placeholder(name, "Person")
        roles = {"Person", "Company", *COMPANY_LABELS.values()}
        for part in re.findall(r"[A-Za-z][A-Za-z'-]{2,}", name):
            if part[0].isupper() and part not in self.mapping and part not in roles:
                self.mapping[part], self.kinds[part] = p, "Person"
                self.by_norm.setdefault(norm(part), p)
        return p

    # ----- pass 2 -----

    def _rx(self) -> re.Pattern:
        """One regex of all known strings, longest first, matching only at word edges (cached)."""
        if self._cache is None or self._cache[0] != len(self.mapping):
            keys = sorted(self.mapping, key=len, reverse=True)
            pattern = "|".join(_pattern(k) for k in keys)
            self._cache = (len(self.mapping), re.compile(pattern))
        return self._cache[1]

    def apply(self, text: str) -> str:
        """Pass 2: replace every known string with its placeholder."""
        if not self.mapping:
            return text
        return self._rx().sub(lambda m: self.mapping.get(m.group(0)) or self.by_norm[norm(m.group(0))], text)

    def spans(self, text: str) -> list[tuple[int, int]]:
        """Where in this text the known strings are (for black boxes on images)."""
        return [m.span() for m in self._rx().finditer(text)] if self.mapping else []


# ---------- CSV: columns by name, every cell by pattern ----------


def column_role(header: str) -> str | None:
    """Which placeholder a whole column gets. Money columns like carrier_linehaul are NOT touched."""
    h = re.sub(r"[^a-z]+", "_", header.lower()).strip("_")
    if h.endswith("phone") or h in ("tel", "fax", "cell"):
        return "phone"
    if h.endswith("email"):
        return "email"
    if h.endswith("address") or h == "street":
        return "address"
    base = h.removesuffix("_name")
    roles = {"carrier": "Carrier", "broker": "Broker", "customer": "Customer", "shipper": "Shipper",
             "consignee": "Consignee", "receiver": "Consignee", "bill_to": "Customer", "facility": "Facility"}
    if base in roles:
        return roles[base]
    if base in ("driver", "dispatcher", "contact", "signed_by", "received_by"):
        return "Person"
    return None


def find_csv(r: Redactor, data: bytes) -> None:
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig", errors="replace"))))
    if not rows:
        return
    roles = [column_role(h) for h in rows[0]]
    for row in rows[1:]:
        for role, cell in zip(roles, row, strict=False):
            if role and cell.strip():
                r.add_person(cell) if role == "Person" else r.placeholder(cell, role)
    for row in rows:
        for cell in row:
            r.find(cell)
            r.find_loose(cell)


def redact_csv(r: Redactor, data: bytes) -> bytes:
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig", errors="replace"))))
    buf = io.StringIO()
    w = csv.writer(buf)
    for i, row in enumerate(rows):
        w.writerow(row if i == 0 else [r.apply(c) for c in row])
    return buf.getvalue().encode()


# ---------- PDFs and images ----------


def parse(filename: str, data: bytes):
    """The app's own parser chain (pypdf, then local RapidOCR). Paid parsers are switched off in main()."""
    from app.extraction.parsers import parse_file

    return parse_file(filename, data)


def text_pdf(pages: list[str], title: str) -> bytes:
    """A plain text PDF, one page per source page, stamped REDACTED COPY on every page."""
    from fpdf import FPDF

    pdf = FPDF(format="Letter")
    pdf.set_auto_page_break(True, margin=15)
    for text in pages or [""]:
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_text_color(180, 0, 0)
        pdf.cell(0, 6, STAMP, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 8)
        pdf.set_text_color(110, 110, 110)
        pdf.cell(0, 5, _latin1(f"source: {title}"), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)
        pdf.set_text_color(0, 0, 0)
        pdf.set_font("Courier", "", 10)
        for line in text.splitlines():
            pdf.multi_cell(0, 5, _latin1(line) or " ", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def _latin1(s: str) -> str:
    """fpdf2's built-in fonts only know Latin-1; other characters become '?'."""
    return s.encode("latin-1", errors="replace").decode("latin-1")


def ocr_rows(img) -> list[tuple[str, list[tuple[int, int]], list[list]]]:
    """OCR one page image at WORD level: [(row text, each word's (start, end) in it, each word's quad)].

    ParsedDoc only keeps one box per line, which is too coarse to black out one name in a row,
    so the boxes are read again here with the same engine and the same row logic as ocr.py.
    Quads are the 4 corners in the ORIGINAL image (tilt included), so nothing needs un-rotating.
    """
    from app.extraction.ocr import Word, engine, estimate_angle, group_rows, straighten

    result = engine()(img)
    if result.boxes is None or not len(result.boxes):
        return []
    quads = [[(float(x), float(y)) for x, y in q] for q in result.boxes]
    angle = estimate_angle(quads)
    flat = straighten(quads, angle, img.width / 2, img.height / 2)
    words, quad_of = [], {}
    for text, score, box, quad in zip(result.txts, result.scores, flat, quads, strict=False):
        if text.strip():
            w = Word(text, float(score), *box)
            words.append(w)
            quad_of[id(w)] = quad
    rows = []
    for row in group_rows(words):
        text, offsets = "", []
        for i, w in enumerate(row):  # the same joining rule as ocr.row_text
            if i:
                gap = w.left - row[i - 1].right
                text += "  " if gap > 1.2 * max(row[i - 1].height, w.height) else " "
            offsets.append((len(text), len(text) + len(w.text)))
            text += w.text
        rows.append((text, offsets, [quad_of[id(w)] for w in row]))
    return rows


def span_polys(spans: list[tuple[int, int]], offsets: list[tuple[int, int]], quads: list[list]) -> list[list]:
    """Black-box polygons for the spans of one row.

    A span can cover whole words or part of one OCR box ("Malone(555)" is one box); the part is
    cut along the box's own (tilted) edges by character position, with half a character of padding.
    """
    polys = []
    for a, b in spans:
        for (s0, s1), q in zip(offsets, quads, strict=False):
            lo, hi = max(a, s0), min(b, s1)
            if lo >= hi:
                continue
            n = s1 - s0
            f0, f1 = max(0.0, (lo - s0 - 0.5) / n), min(1.0, (hi - s0 + 0.5) / n)
            (tl, tr, br, bl) = q

            def at(p, r, f):
                return (p[0] + (r[0] - p[0]) * f, p[1] + (r[1] - p[1]) * f)

            top0, top1, bot1, bot0 = at(tl, tr, f0), at(tl, tr, f1), at(bl, br, f1), at(bl, br, f0)
            dy = 0.15 * ((bot0[1] - top0[1]) + (bot1[1] - top1[1])) / 2  # a little taller than the text
            polys.append([(top0[0], top0[1] - dy), (top1[0], top1[1] - dy), (bot1[0], bot1[1] + dy),
                          (bot0[0], bot0[1] + dy)])
    return polys


def black_box_page(img, r: Redactor):
    """Draw black boxes over every sensitive string on one page image. Returns (image, boxes drawn).

    The REDACTED COPY stamp goes on a new white band ABOVE the page, so it hides nothing.
    """
    from PIL import Image, ImageDraw

    img = img.copy()
    draw = ImageDraw.Draw(img)
    drawn = 0
    for text, offsets, quads in ocr_rows(img):
        for poly in span_polys(r.spans(text), offsets, quads):
            draw.polygon(poly, fill=(0, 0, 0))
            drawn += 1
    out = Image.new("RGB", (img.width, img.height + 30), (255, 255, 255))
    out.paste(img, (0, 30))
    ImageDraw.Draw(out).text((8, 8), STAMP, fill=(180, 0, 0))
    return out, drawn


def clean_image(img):
    """A fresh copy of the pixels only: no EXIF (phone photos store GPS and the phone model)."""
    from PIL import Image

    out = Image.new("RGB", img.size)
    out.paste(img.convert("RGB"))
    return out


# ---------- one folder ----------


@dataclass
class Item:
    path: Path
    data: bytes
    doc: object | None = None  # ParsedDoc for PDFs and images


def redact_dir(in_dir: Path, out_dir: Path, r: Redactor | None = None, log=print) -> Redactor:
    """Redact every supported file in in_dir into out_dir. Returns the Redactor (with its map)."""
    from app.extraction.ocr import page_images

    r = r or Redactor()
    items = []
    for path in sorted(p for p in in_dir.rglob("*") if p.is_file()):
        if path.suffix.lower() not in SUPPORTED:
            log(f"skip  {path.name}  (type not supported: {path.suffix or 'none'})")
            continue
        items.append(Item(path, path.read_bytes()))

    # pass 1: find, across ALL files, so placeholders agree between documents
    texts: list[str] = []
    for it in items:
        kind = it.path.suffix.lower()
        texts.append(it.path.stem.replace("_", " "))
        if kind == ".csv":
            find_csv(r, it.data)
        elif kind == ".txt":
            texts.append(it.data.decode("utf-8", errors="replace"))
        else:
            it.doc = parse(it.path.name, it.data)
            texts += [p.text for p in it.doc.pages]
    for t in texts:  # labelled values first, so "Carrier: X LLC" makes X "Carrier A", not "Company A"
        r.find(t)
    for t in texts:
        r.find_loose(t)

    # pass 2: write
    out_dir.mkdir(parents=True, exist_ok=True)
    for it in items:
        rel = it.path.relative_to(in_dir)
        out = out_dir / rel.parent / (r.apply(rel.stem.replace("_", " ")).replace(" ", "_") + it.path.suffix.lower())
        out.parent.mkdir(parents=True, exist_ok=True)
        kind = it.path.suffix.lower()
        if kind == ".csv":
            out.write_bytes(redact_csv(r, it.data))
            log(f"csv   {rel} → {out.name}")
        elif kind == ".txt":
            out.write_text(f"{STAMP}\n\n" + r.apply(it.data.decode("utf-8", errors="replace")))
            log(f"text  {rel} → {out.name}")
        else:
            doc = it.doc
            ocr_pages = [p for p in doc.pages if p.lines and all(ln.box is not None for ln in p.lines)]
            if ocr_pages and len(ocr_pages) == len(doc.pages):
                # every page came from OCR with boxes: keep the picture, black out the words
                images = page_images(it.data, [p.number for p in doc.pages])
                pages, drawn = [], 0
                for p in doc.pages:
                    img, n = black_box_page(clean_image(images[p.number]), r)
                    pages.append(img)
                    drawn += n
                if kind == ".pdf":
                    buf = io.BytesIO()
                    pages[0].save(buf, format="PDF", save_all=True, append_images=pages[1:], resolution=200)
                    out.write_bytes(buf.getvalue())
                else:
                    pages[0].save(out, format="PNG" if kind == ".png" else "JPEG", quality=90)
                log(f"boxes {rel} → {out.name}  ({drawn} black boxes; CHECK IT BY EYE)")
            else:
                # native text (or OCR without boxes): write the redacted text as a new PDF
                out = out.with_suffix(".pdf")
                out.write_bytes(text_pdf([r.apply(p.text) for p in doc.pages], out.name))
                log(f"text  {rel} → {out.name}  (text PDF, original layout not kept)")
            for w in doc.warnings:
                log(f"      note: {r.apply(w)}")

    map_path = out_dir / MAP_NAME
    map_path.write_text(json.dumps({
        "WARNING": "This file holds the REAL names, phones and addresses. Never commit, upload or share it.",
        "mapping": [{"original": k, "placeholder": v, "kind": r.kinds.get(k, "")} for k, v in r.mapping.items()],
    }, indent=1))
    log(f"\nmap   {map_path}  ({len(r.mapping)} strings)")
    log("      WARNING: this map holds the real names. NEVER commit it. Keep it inside private_docs/.")
    return r


# ---------- safety: is the output folder ignored by git? ----------


def git_ignored(path: Path) -> bool | None:
    """True/False if path is inside a git repo; None if it is not in one (nothing to check)."""
    try:
        here = path.resolve()
        while not here.exists():  # the folder may not exist yet: ask git from its nearest parent
            here = here.parent
        top = subprocess.run(["git", "-C", str(here), "rev-parse", "--show-toplevel"],
                             capture_output=True, text=True, timeout=10)
        if top.returncode != 0:
            return None
        probe = path.resolve() / "probe_redacted_copy.pdf"  # a normal file name: would a redacted COPY be tracked?
        res = subprocess.run(["git", "-C", top.stdout.strip(), "check-ignore", "-q", str(probe)],
                             capture_output=True, timeout=10)
        return {0: True, 1: False}.get(res.returncode)  # 128 = git could not tell
    except (OSError, subprocess.SubprocessError):
        return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Redact real freight documents into copies that are safer to use.")
    ap.add_argument("in_dir", type=Path)
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--allow-unignored", action="store_true",
                    help="write even if git would track the output folder (not recommended)")
    args = ap.parse_args(argv)

    # No paid calls, whatever .env says: these win over .env values (see app/config.py).
    os.environ.update({"VLM_ENABLED": "0", "LLM_API_KEY": "", "EXTRACT_MODE": "rules", "CALL_BRAIN": "keyword"})

    if not args.in_dir.is_dir():
        print(f"no such folder: {args.in_dir}", file=sys.stderr)
        return 2
    if git_ignored(args.out_dir) is False and not args.allow_unignored:
        print(f"STOP: git would track {args.out_dir}. Put the output inside private_docs/ "
              "(it is git-ignored), or pass --allow-unignored.", file=sys.stderr)
        return 3
    redact_dir(args.in_dir, args.out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
