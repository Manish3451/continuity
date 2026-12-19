"""Vision LLM (VLM) parser: page images → text lines, for what OCR reads badly.

    pages OCR found "poor" (low confidence, handwriting, stamps, photos)
        │ render each page to PNG (ocr.page_images), base64
        │ batches of ≤ 5 pages per call (chunking.vlm_batches)
        ▼
    OpenRouter chat call, OpenAI-style image content:
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}}
        ▼
    JSON {"pages": [{"page": 1, "lines": [{"text": "...", "confidence": 0.9}]}]}
        ▼
    ParsedDoc lines (one per text line, left to right, top to bottom), parser="vlm"

It costs money, so it runs only when ALL of these hold:
  1. an LLM key is set (LLM_API_KEY) AND you switched it on (VLM_ENABLED=1 in .env),
  2. OCR was poor on the page (see ocr.poor_reason) — parse_file only reaches it then,
  3. we are not inside the test suite, unless a test hands in a fake client.
Every call goes through clients.meter(), which has a hard spending cap.
"""

from __future__ import annotations

import base64
import io
import os

from app import config
from app.extraction.chunking import vlm_batches
from app.extraction.clients import ClientError, LLMClient, parse_json
from app.extraction.ocr import ImageError, page_images
from app.extraction.parsed import Line, Page, ParsedDoc

VLM_DPI = 150  # enough for a model to read; keeps images (and cost) small
MAX_SIDE = 1600  # pixels; bigger images are shrunk before sending
DEFAULT_CONFIDENCE = 0.85  # the model's own guess is a self-report, so we never give it 1.0

PROMPT = """Transcribe these freight document page images exactly, as a careful clerk would.

Rules:
- One entry per printed or handwritten line, top to bottom. Keep a label and its value on the
  same line ("Time in:  08:00"), with two spaces between columns.
- Copy text character for character. Do not fix spelling, do not add anything.
- Handwriting, stamps and signatures: transcribe them too; a signature with no readable name
  is "[signature]". Crossed-out text is "[struck: <text>]".
- confidence: 0 to 1, how sure you are of that line. Use < 0.5 for anything you had to guess.

Pages in this message, in order: {pages}

Reply with JSON only:
{{"pages": [{{"page": <number>, "lines": [{{"text": "<line>", "confidence": <0..1>}}]}}]}}"""

# Set by tests to a client with a fake HTTP transport. Never a real key in tests.
TEST_CLIENT: LLMClient | None = None


class VLMNotAvailable(Exception):
    """No key, or running inside the tests without a fake client."""


def running_tests() -> bool:
    return "PYTEST_CURRENT_TEST" in os.environ


def get_client(client: LLMClient | None = None) -> LLMClient:
    """The client to use, or VLMNotAvailable. This is the one gate in front of every paid VLM call."""
    if client is not None:
        return client
    if TEST_CLIENT is not None:
        return TEST_CLIENT
    if running_tests():
        raise VLMNotAvailable("vlm is disabled inside tests (no fake client given)")
    if not config.get("LLM_API_KEY"):
        raise VLMNotAvailable("vlm is not configured (needs LLM_API_KEY)")
    if config.get("VLM_ENABLED") != "1":  # a key is not permission to spend: opt in explicitly
        raise VLMNotAvailable("vlm is off (set VLM_ENABLED=1 in .env to allow paid page reading)")
    return LLMClient(model=config.get("VLM_MODEL") or None)


def png_data_url(img) -> str:
    img = img.copy()
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _message(numbers: list[int], images: dict) -> list[dict]:
    content: list[dict] = [{"type": "text", "text": PROMPT.format(pages=", ".join(map(str, numbers)))}]
    content += [{"type": "image_url", "image_url": {"url": png_data_url(images[n])}} for n in numbers]
    return [{"role": "user", "content": content}]


def _lines(page: int, raw_lines: list) -> list[Line]:
    out = []
    for item in raw_lines:
        text = str(item.get("text", "") if isinstance(item, dict) else item).strip()
        if not text:
            continue
        try:
            conf = float(item.get("confidence", DEFAULT_CONFIDENCE)) if isinstance(item, dict) else DEFAULT_CONFIDENCE
        except (TypeError, ValueError):
            conf = DEFAULT_CONFIDENCE
        out.append(Line(page=page, number=len(out) + 1, text=text,
                        confidence=round(min(max(conf, 0.0), DEFAULT_CONFIDENCE), 3)))
    return out


def vlm_pages(data: bytes, pages: list[int] | None, client: LLMClient) -> tuple[list[Page], float]:
    """Transcribe pages with the vision model, ≤ 5 per call. Returns (pages, cost in USD)."""
    images = page_images(data, pages, dpi=VLM_DPI)
    numbers = sorted(images)
    out: dict[int, Page] = {n: Page(number=n, needs_ocr=True) for n in numbers}
    cost = 0.0
    for batch in vlm_batches(numbers):
        r = client.chat(_message(batch, images), max_tokens=1500 * len(batch), json_mode=True)
        cost += r.cost_usd
        reply = parse_json(r.content).get("pages") or []
        for i, item in enumerate(reply):
            if not isinstance(item, dict):
                continue
            n = item.get("page")
            n = n if n in out else (batch[i] if i < len(batch) else None)  # trust the order if numbers are off
            if n is None:
                continue
            lines = _lines(n, item.get("lines") or [])
            out[n] = Page(number=n, lines=lines, needs_ocr=not lines)
    return [out[n] for n in numbers], cost


def parse_vlm(filename: str, data: bytes, pages: list[int] | None = None,
              client: LLMClient | None = None) -> ParsedDoc:
    """The parser slot in parsers.CHAINS. Raises VLMNotAvailable when it must not run."""
    llm = get_client(client)
    kind = "pdf" if data.startswith(b"%PDF") else "image"
    try:
        got, cost = vlm_pages(data, pages, llm)
    except ImageError as e:
        raise ClientError(f"vlm: {e}") from e
    return ParsedDoc(filename=filename, file_type=kind, parser="vlm", pages=got,
                     warnings=[f"vlm: {len(got)} page(s), ${cost:.4f}"])


parse_vlm.per_page = True


def vlm_extract(filename: str, data: bytes, doc_type: str, client: LLMClient | None = None):
    """Helper for photos the OCR can't read at all: VLM transcription → the normal extract step.

    The quote check and verify.py then run on the VLM's transcription, as for any parser.
    """
    from app.extraction.extract import extract

    llm = get_client(client)
    doc = parse_vlm(filename, data, client=llm)
    return extract(doc, doc_type, mode="rules+llm", client=llm)
