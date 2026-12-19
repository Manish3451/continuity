"""Step 1 PARSE: pick a parser by file type, try them in order, fall back when one fails.

    parse_file("LD-1042_pod.pdf", data)
        file type = "pdf"  →  chain = [pypdf, llmwhisperer, azure_layout]
          pypdf        → got text?  yes → done
                                    no (a scan) → try the next one
          llmwhisperer → not configured yet (paid, needs key) → skip
          azure_layout → not configured yet                   → skip
        → return the best result so far, with a warning: "needs OCR"

This is the Toolwise idea in its simplest form: an ordered list of tools, with fallback.
E4 makes the order learn from which parser actually works per document type.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Callable
from pathlib import Path

from app.extraction.parsed import Line, Page, ParsedDoc, Table

MIN_TEXT_CHARS = 20  # a PDF page with less text than this is treated as a scan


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


def parse_image_placeholder(filename: str, data: bytes) -> ParsedDoc:
    """No free OCR: return one empty page marked needs_ocr so the router tries an OCR parser."""
    return ParsedDoc(filename=filename, file_type="image", parser="none",
                     pages=[Page(number=1, needs_ocr=True)])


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
    "pdf": [parse_pdf_pypdf, llmwhisperer, azure_layout],
    "image": [parse_image_placeholder, llmwhisperer, azure_layout],
    "xlsx": [parse_excel_pandas],
    "xls": [parse_excel_pandas, llamaparse],
    "csv": [parse_csv],
    "docx": [parse_docx, llamaparse],
    "doc": [llamaparse],
    "txt": [parse_txt],
}


def parse_file(filename: str, data: bytes) -> ParsedDoc:
    """Try each parser for this file type in order. Stop at the first good result.

    'Good' = parsed without error and no page still needs OCR. If nothing is good, return
    the best partial result (with warnings), so the file is never silently lost.
    """
    kind = file_type(filename, data)
    best: ParsedDoc | None = None
    notes: list[str] = []
    for parser in CHAINS[kind]:
        try:
            doc = parser(filename, data)
        except NotConfigured as e:
            notes.append(str(e))
            continue
        except ParseError as e:
            notes.append(str(e))
            continue
        if not doc.needs_ocr:
            doc.warnings = notes
            return doc
        notes.append(f"{doc.parser}: no text layer on some pages, needs OCR")
        best = best or doc
    if best is None:
        raise ParseError(f"no parser could read {filename}: " + "; ".join(notes))
    best.warnings = notes
    return best
