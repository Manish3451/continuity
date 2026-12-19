"""Step 1 PARSE: pick a parser by file type, try them in order, fall back when one fails.

    parse_file("LD-1042_pod.pdf", data)
        file type = "pdf"  →  chain = [pypdf, rapidocr, vlm, llmwhisperer, azure_layout]
          pypdf     → text on every page?            yes → done (free, exact)
                      page 2 has no text (a scan)    → only page 2 goes on
          rapidocr  → OCR page 2 (free, local)       good? → done
                      confidence too low ("poor")    → page 2 goes on
          vlm       → vision LLM reads page 2         (paid: only with LLM_API_KEY, never in tests)
          llmwhisperer / azure_layout → not configured (no accounts) → skip
        → pages are merged: each page keeps the best text any parser found for it

"poor" OCR (ocr.poor_reason): no text, < 20 characters, mean confidence < 0.6, or more than
30% of the lines below 0.5. A page that is still poor at the end gets a warning, never a guess.
An almost empty first page before real content (a fax cover sheet) is dropped, with a warning.

This is the Toolwise idea: an ordered list of tools, with fallback. router.py records how each
parser did, and (ROUTER_REORDER=1) can reorder the chain by what actually works.
"""

from __future__ import annotations

import csv
import io
import time
from collections.abc import Callable
from pathlib import Path

from app.extraction import router as routing
from app.extraction.clients import ClientError, meter
from app.extraction.ocr import mean_confidence, parse_rapidocr, poor_reason
from app.extraction.parsed import Line, Page, ParsedDoc, Table
from app.extraction.vlm import VLMNotAvailable, parse_vlm

MIN_TEXT_CHARS = 20  # a PDF page with less text than this is treated as a scan
COVER_MAX_CHARS = 40  # a first page with less text than this, before real pages, is a cover sheet


class NotConfigured(Exception):
    """A parser that needs an API key or a paid service we haven't turned on."""


class ParseError(Exception):
    pass


Parser = Callable[[str, bytes], ParsedDoc]


# ---------- file type ----------

EXTENSIONS = {
    ".pdf": "pdf",
    ".png": "image", ".jpg": "image", ".jpeg": "image",
    ".xlsx": "xlsx", ".xls": "xls",
    ".csv": "csv",
    ".docx": "docx", ".doc": "doc",
    ".txt": "txt",
}


def file_type(filename: str, data: bytes) -> str:
    """Trust the file's first bytes over its name when they disagree (e.g. a PDF saved as .txt)."""
    if data.startswith(b"%PDF"):
        return "pdf"
    if data.startswith(b"\x89PNG") or data.startswith(b"\xff\xd8\xff"):
        return "image"
    kind = EXTENSIONS.get(Path(filename).suffix.lower())
    if kind is None:
        raise ParseError(f"unsupported file type: {filename}")
    return kind


def _lines(page: int, text: str) -> list[Line]:
    rows = [t.rstrip() for t in text.splitlines() if t.strip()]
    return [Line(page=page, number=i, text=t) for i, t in enumerate(rows, start=1)]


# ---------- free parsers ----------


def parse_pdf_pypdf(filename: str, data: bytes) -> ParsedDoc:
    """Native PDF text and form fields. A page with (almost) no text is marked needs_ocr."""
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as e:  # corrupt or encrypted file
        raise ParseError(f"pypdf could not open {filename}: {e}") from e
    pages = []
    for n, p in enumerate(reader.pages, start=1):
        text = p.extract_text() or ""
        pages.append(Page(number=n, lines=_lines(n, text), needs_ocr=len(text.strip()) < MIN_TEXT_CHARS))
    fields = {}
    for name, field in (reader.get_fields() or {}).items():
        value = field.get("/V")
        if value not in (None, ""):
            fields[name] = str(value)
    return ParsedDoc(filename=filename, file_type="pdf", parser="pypdf", pages=pages, form_fields=fields)


def _table_doc(filename: str, kind: str, parser: str, sheets: list[tuple[str, list[list[str]]]]) -> ParsedDoc:
    """Spreadsheets: each sheet becomes a Table and a 'page' of 'col: value | col: value' lines."""
    pages, tables = [], []
    for n, (_, rows) in enumerate(sheets, start=1):
        if not rows:
            continue
        header, *body = rows
        tables.append(Table(page=n, rows=rows))
        text = "\n".join(" | ".join(f"{h}: {v}" for h, v in zip(header, row, strict=False)) for row in body)
        pages.append(Page(number=n, lines=_lines(n, text)))
    return ParsedDoc(filename=filename, file_type=kind, parser=parser, pages=pages, tables=tables)


def parse_csv(filename: str, data: bytes) -> ParsedDoc:
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig", errors="replace"))))
    rows = [r for r in rows if any(c.strip() for c in r)]
    return _table_doc(filename, "csv", "csv", [("csv", rows)])


def parse_excel_pandas(filename: str, data: bytes) -> ParsedDoc:
    import pandas as pd

    try:
        frames = pd.read_excel(io.BytesIO(data), sheet_name=None, dtype=str, header=None)
    except ImportError as e:  # old .xls needs the xlrd package, which we don't ship yet
        raise NotConfigured(f"Excel parser missing a dependency: {e}") from e
    sheets = []
    for name, df in frames.items():
        df = df.fillna("")
        sheets.append((str(name), [[str(c) for c in row] for row in df.values.tolist()]))
    kind = "xls" if filename.lower().endswith(".xls") else "xlsx"
    return _table_doc(filename, kind, "pandas", sheets)


def parse_docx(filename: str, data: bytes) -> ParsedDoc:
    import docx

    d = docx.Document(io.BytesIO(data))
    text = "\n".join(p.text for p in d.paragraphs)
    tables = [Table(rows=[[c.text for c in r.cells] for r in t.rows]) for t in d.tables]
    for t in tables:  # table text also goes into the lines, so extraction can see it
        text += "\n" + "\n".join(" | ".join(r) for r in t.rows)
    # Word files have no fixed pages; we call the whole document page 1.
    return ParsedDoc(filename=filename, file_type="docx", parser="python-docx",
                     pages=[Page(number=1, lines=_lines(1, text))], tables=tables)


def parse_txt(filename: str, data: bytes) -> ParsedDoc:
    text = data.decode("utf-8", errors="replace")
    return ParsedDoc(filename=filename, file_type="txt", parser="plain",
                     pages=[Page(number=1, lines=_lines(1, text))])


# ---------- paid parsers: slots for E5 (they need keys and your OK) ----------


def _not_configured(name: str) -> Parser:
    def parser(filename: str, data: bytes) -> ParsedDoc:
        raise NotConfigured(f"{name} is not configured (needs an API key)")

    parser.__name__ = name
    return parser


llmwhisperer = _not_configured("llmwhisperer")  # layout-preserving OCR for scans and photos
azure_layout = _not_configured("azure_layout")  # Azure Document Intelligence Layout: tables, page angle
llamaparse = _not_configured("llamaparse")  # .doc and complex documents


# ---------- the router ----------

CHAINS: dict[str, list[Parser]] = {
    "pdf": [parse_pdf_pypdf, parse_rapidocr, parse_vlm, llmwhisperer, azure_layout],
    "image": [parse_rapidocr, parse_vlm, llmwhisperer, azure_layout],
    "xlsx": [parse_excel_pandas],
    "xls": [parse_excel_pandas, llamaparse],
    "csv": [parse_csv],
    "docx": [parse_docx, llamaparse],
    "doc": [llamaparse],
    "txt": [parse_txt],
}


def _run(parser: Parser, filename: str, data: bytes, todo: list[int] | None) -> ParsedDoc:
    """OCR / VLM parsers can work on only the pages that still need text."""
    if todo is not None and getattr(parser, "per_page", False):
        return parser(filename, data, pages=todo)
    return parser(filename, data)


def _todo(doc: ParsedDoc) -> list[int]:
    """Pages whose text is missing or too poor to trust."""
    return [p.number for p in doc.pages if poor_reason(p)]


def _merge(best: ParsedDoc | None, new: ParsedDoc) -> ParsedDoc:
    """Keep the best version of every page: a page replaces the old one if it is better."""
    if best is None:
        return new
    pages = {p.number: p for p in best.pages}
    used = False
    for p in new.pages:
        old = pages.get(p.number)
        if old is None or (poor_reason(old) and not poor_reason(p)) or \
                (poor_reason(old) and poor_reason(p) and mean_confidence(p) > mean_confidence(old)):
            pages[p.number] = p
            used = True
    best.pages = [pages[n] for n in sorted(pages)]
    if used and new.parser not in best.parser.split("+"):
        best.parser += "+" + new.parser  # e.g. "pypdf+rapidocr" for a mixed PDF
    best.warnings += new.warnings
    return best


def drop_cover_page(doc: ParsedDoc) -> None:
    """Drop page 1 if it is almost empty and real content follows (fax cover, separator sheet)."""
    if len(doc.pages) < 2:
        return
    first, rest = doc.pages[0], doc.pages[1:]
    chars = len(first.text.strip())
    if chars < COVER_MAX_CHARS and any(len(p.text.strip()) >= COVER_MAX_CHARS for p in rest):
        doc.pages = rest  # page numbers stay as in the file, so evidence still points to the right page
        doc.warnings.append(f"page {first.number} dropped as a cover page ({chars} characters)")


def _success(doc: ParsedDoc, todo: list[int] | None) -> tuple[bool, float]:
    """Did this attempt give usable text for the pages it was asked to read?"""
    pages = [p for p in doc.pages if todo is None or p.number in todo]
    ok = bool(pages) and not any(poor_reason(p) for p in pages)
    conf = sum(mean_confidence(p) for p in pages) / len(pages) if pages else 0.0
    return ok, conf


def parse_file(filename: str, data: bytes, doc_type: str = "any") -> ParsedDoc:
    """Try each parser for this file type in order, page by page, until every page is good.

    'Good' page = has text and is not poor OCR. If some pages are never good, return the best
    partial result (with warnings), so the file is never silently lost.
    """
    kind = file_type(filename, data)
    r = routing.router()
    chain = r.order(kind, CHAINS[kind], doc_type) if routing.reorder_enabled() else CHAINS[kind]
    best: ParsedDoc | None = None
    notes: list[str] = []
    for parser in chain:
        todo = _todo(best) if best is not None else None
        name = routing.parser_name(parser)
        start, spent = time.perf_counter(), meter().spent_usd
        try:
            doc = _run(parser, filename, data, todo)
        except (NotConfigured, VLMNotAvailable) as e:
            notes.append(str(e))
            continue
        except (ParseError, ClientError) as e:
            notes.append(f"{name}: {e}")
            r.record(kind, name, False, seconds=time.perf_counter() - start, doc_type=doc_type)
            continue
        ok, conf = _success(doc, todo)
        r.record(kind, name, ok, conf, time.perf_counter() - start, meter().spent_usd - spent, doc_type)
        best = _merge(best, doc)
        if not _todo(best):
            break
        notes.append(f"{doc.parser}: some pages have no text or poor text, trying the next parser")
    if best is None:
        raise ParseError(f"no parser could read {filename}: " + "; ".join(notes))
    for p in best.pages:
        reason = poor_reason(p)
        if reason and not p.needs_ocr:
            notes.append(f"page {p.number}: {reason}, needs human check")
    if kind == "pdf":
        drop_cover_page(best)
    best.warnings = notes + [w for w in best.warnings if w not in notes]
    return best
