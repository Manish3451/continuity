"""ParsedDoc: the ONE shape every parser returns, free or paid.

    pypdf ─┐
    pandas ┤
    docx  ─┼──▶ ParsedDoc ──▶ scope ──▶ chunk ──▶ extract ──▶ verify
    LLMWhisperer / Azure DI (later) ─┘

Lines keep their page, line number, confidence and box, so a later step can always point
back to WHERE a value came from (the evidence the verify step needs).
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class Box(BaseModel):
    """Bounding box in page units, after correcting for page rotation."""

    left: float
    top: float
    right: float
    bottom: float


class Line(BaseModel):
    page: int  # 1-based
    number: int  # line number within the page, 1-based
    text: str
    confidence: float = 1.0  # 1.0 for native text; OCR engines report less
    box: Box | None = None


class Page(BaseModel):
    number: int
    lines: list[Line] = Field(default_factory=list)
    angle: float = 0.0  # page rotation in degrees (Azure DI reports this for scans)
    needs_ocr: bool = False  # no text layer: a scan or photo

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)


class Table(BaseModel):
    """A table as rows of cells (first row = header). Use .to_frame() for a pandas DataFrame."""

    page: int | None = None
    rows: list[list[str]]

    def to_frame(self):
        import pandas as pd

        header, *body = self.rows or [[]]
        return pd.DataFrame(body, columns=header)


class ParsedDoc(BaseModel):
    filename: str
    file_type: str  # "pdf", "image", "xlsx", "csv", "docx", "txt"
    parser: str  # which parser produced this, e.g. "pypdf"
    pages: list[Page] = Field(default_factory=list)
    tables: list[Table] = Field(default_factory=list)
    form_fields: dict[str, str] = Field(default_factory=dict)  # native PDF form fields
    warnings: list[str] = Field(default_factory=list)

    @property
    def text(self) -> str:
        """All text, with a page-break marker between pages (as layout-preserving OCR does)."""
        return "\n<<<page break>>>\n".join(p.text for p in self.pages)

    @property
    def needs_ocr(self) -> bool:
        """True if any page has no text layer: route it to an OCR parser (paid, later)."""
        return any(p.needs_ocr for p in self.pages)
