"""Free, local OCR for scans and photos: RapidOCR (ONNX models, runs on the CPU, no account).

    scan.pdf / photo.jpg
        │ 1. render      PDF page → PNG at 200 dpi (pypdfium2); images are opened with Pillow
        │ 2. RapidOCR    → boxes (4 corner points), texts, scores (0..1)
        │ 3. angle       tilted text has sloped box tops → median slope = page angle
        │ 4. straighten  rotate every box by -angle, so rows are level again
        │ 5. rows        boxes whose centres share a height → one line, left to right
        ▼
    Page(lines=[Line("Load #:  LD-1042", confidence=0.99, box=...)], angle=-3.0)

Why step 5 matters ("layout-preserving"): RapidOCR returns "Load #:" and "LD-1042" as two
separate boxes. Read in plain order you get word soup; grouped by row you get the line a
person sees, and the label rules can read it. A wide gap between boxes becomes two spaces,
so columns stay visible.

Boxes are stored as fractions of the page (0..1) AFTER straightening; Page.angle says how
much the content was rotated (degrees, counter-clockwise, like Pillow's rotate()). A viewer
that draws highlights on the original image rotates them back by that angle.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass
from functools import lru_cache
from statistics import median

from app.extraction.parsed import Box, Line, Page, ParsedDoc

RENDER_DPI = 200
MIN_SCORE = 0.3  # RapidOCR drops boxes below 0.5 by default; we keep them and flag them instead
LOW_CONFIDENCE = 0.5  # a line below this gets a "needs human check" flag later (verify.py)

# "poor" OCR page = send it to the vision model (if one is configured)
POOR_MEAN_CONFIDENCE = 0.6  # mean line confidence below this
POOR_MIN_CHARS = 20  # or almost no text found
POOR_LOW_SHARE = 0.3  # or more than 30% of the lines are low-confidence


class ImageError(Exception):
    """The bytes are not an image or PDF we can open."""


@lru_cache
def engine():
    """One RapidOCR engine per process (loading the models takes a moment)."""
    from rapidocr import RapidOCR

    return RapidOCR(params={"Global.log_level": "critical", "Global.text_score": MIN_SCORE})


# ---------- 1. pages as images ----------


def page_images(data: bytes, pages: list[int] | None = None, dpi: int = RENDER_DPI) -> dict:
    """{page number: Pillow image}. PDFs are rendered page by page; an image file is page 1."""
    if data.startswith(b"%PDF"):
        import pypdfium2 as pdfium

        try:
            pdf = pdfium.PdfDocument(data)
        except Exception as e:
            raise ImageError(f"cannot open PDF: {e}") from e
        try:
            wanted = pages or list(range(1, len(pdf) + 1))
            return {n: pdf[n - 1].render(scale=dpi / 72).to_pil().convert("RGB")
                    for n in wanted if 1 <= n <= len(pdf)}
        finally:
            pdf.close()
    from PIL import Image, ImageOps

    try:
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img)  # phone photos store "rotate me" in EXIF
        return {1: img.convert("RGB")}
    except Exception as e:
        raise ImageError(f"cannot open image: {e}") from e


# ---------- 2-5. OCR one page ----------


@dataclass
class Word:
    """One RapidOCR box, straightened."""

    text: str
    score: float
    left: float
    top: float
    right: float
    bottom: float

    @property
    def middle(self) -> float:
        return (self.top + self.bottom) / 2

    @property
    def height(self) -> float:
        return self.bottom - self.top


def estimate_angle(quads: list) -> float:
    """Page angle in degrees (counter-clockwise) from the slope of each box's top edge.

    Each quad is [top-left, top-right, bottom-right, bottom-left]. Short boxes ("2") give
    noisy slopes, so only boxes at least 3x wider than tall count.
    """
    slopes = []
    for q in quads:
        (x1, y1), (x2, y2) = q[0], q[1]
        width, height = x2 - x1, abs(q[3][1] - q[0][1]) or 1
        if width > 3 * height:
            slopes.append(math.degrees(math.atan2(y2 - y1, width)))
    # image y points DOWN, so a top edge rising to the right (negative slope) = counter-clockwise
    return -median(slopes) if slopes else 0.0


def straighten(quads: list, angle: float, cx: float, cy: float) -> list[tuple[float, float, float, float]]:
    """Rotate every box around the page centre so the text is level; return (left, top, right, bottom)."""
    t = math.radians(-angle)  # the slope angle in image coordinates
    cos, sin = math.cos(t), math.sin(t)
    out = []
    for q in quads:
        pts = [(cx + (x - cx) * cos + (y - cy) * sin, cy - (x - cx) * sin + (y - cy) * cos) for x, y in q]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        out.append((min(xs), min(ys), max(xs), max(ys)))
    return out


def group_rows(words: list[Word]) -> list[list[Word]]:
    """Reading order: top to bottom, and within a row left to right.

    A word joins the current row when its middle is within half a line height of the row's
    middle; otherwise it starts a new row.
    """
    if not words:
        return []
    line_height = median(w.height for w in words) or 1
    rows: list[list[Word]] = []
    for w in sorted(words, key=lambda w: w.middle):
        if rows and abs(w.middle - median(x.middle for x in rows[-1])) <= line_height / 2:
            rows[-1].append(w)
        else:
            rows.append([w])
    return [sorted(r, key=lambda w: w.left) for r in rows]


def row_text(row: list[Word]) -> str:
    """Join a row's words; a gap wider than about two characters becomes two spaces (a column)."""
    text = row[0].text
    for prev, w in zip(row, row[1:], strict=False):
        gap = w.left - prev.right
        text += ("  " if gap > 1.2 * max(prev.height, w.height) else " ") + w.text
    return text


def ocr_page(img, number: int) -> Page:
    """OCR one page image into a Page of reading-order lines."""
    result = engine()(img)
    if result.boxes is None or not len(result.boxes):
        return Page(number=number, needs_ocr=True)  # nothing readable (blank page or bad image)
    quads = [[(float(x), float(y)) for x, y in q] for q in result.boxes]
    width, height = img.size
    angle = estimate_angle(quads)
    boxes = straighten(quads, angle, width / 2, height / 2)
    words = [Word(t, float(s), *b) for t, s, b in zip(result.txts, result.scores, boxes, strict=False) if t.strip()]
    lines = []
    for i, row in enumerate(group_rows(words), start=1):
        lines.append(Line(
            page=number, number=i, text=row_text(row),
            confidence=round(min(w.score for w in row), 3),  # a line is as weak as its weakest word
            box=Box(left=min(w.left for w in row) / width, top=min(w.top for w in row) / height,
                    right=max(w.right for w in row) / width, bottom=max(w.bottom for w in row) / height),
        ))
    return Page(number=number, lines=lines, angle=round(angle, 2), needs_ocr=not lines)


# ---------- quality: is this page good enough, or should the VLM look at it? ----------


def mean_confidence(page: Page) -> float:
    return sum(ln.confidence for ln in page.lines) / len(page.lines) if page.lines else 0.0


def poor_reason(page: Page) -> str | None:
    """Why a page's text is not good enough to trust, or None if it is fine.

    Native PDF text has confidence 1.0 everywhere, so only OCR pages can be "poor".
    """
    if page.needs_ocr or not page.lines:
        return "no text found"
    if all(ln.confidence >= 1.0 for ln in page.lines):
        return None  # native text (PDF text layer, txt, csv...): exact by definition
    chars = sum(len(ln.text.strip()) for ln in page.lines)
    if chars < POOR_MIN_CHARS:
        return f"only {chars} characters found"
    mean = mean_confidence(page)
    if mean < POOR_MEAN_CONFIDENCE:
        return f"mean OCR confidence {mean:.2f} < {POOR_MEAN_CONFIDENCE}"
    low = sum(ln.confidence < LOW_CONFIDENCE for ln in page.lines) / len(page.lines)
    if low > POOR_LOW_SHARE:
        return f"{low:.0%} of lines below confidence {LOW_CONFIDENCE} (handwriting or stamps?)"
    return None


# ---------- the parser ----------


def parse_rapidocr(filename: str, data: bytes, pages: list[int] | None = None) -> ParsedDoc:
    """OCR a scanned PDF or an image. `pages` limits a PDF to the pages that still need text."""
    kind = "pdf" if data.startswith(b"%PDF") else "image"
    try:
        images = page_images(data, pages)
    except ImageError as e:  # keep the file visible (never silently lost), marked as unreadable
        return ParsedDoc(filename=filename, file_type=kind, parser="rapidocr",
                         pages=[Page(number=1, needs_ocr=True)], warnings=[f"rapidocr: {e}"])
    out = [ocr_page(img, n) for n, img in images.items()]
    doc = ParsedDoc(filename=filename, file_type=kind, parser="rapidocr", pages=out)
    for p in out:
        reason = poor_reason(p)
        if reason:
            doc.warnings.append(f"rapidocr page {p.number}: {reason}")
    return doc


parse_rapidocr.per_page = True  # parse_file may pass the list of pages that still need text
