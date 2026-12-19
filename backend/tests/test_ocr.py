"""OCR on SYNTHETIC scans and photos (real RapidOCR, local and free), VLM routing with a fake
HTTP transport, and the parser router's stats. No real API call is ever made here."""

import json
import math

import httpx
import pytest
from PIL import Image

from app.extraction import vlm
from app.extraction.clients import LLMClient
from app.extraction.extract import extract
from app.extraction.ocr import Word, estimate_angle, group_rows, page_images, poor_reason, row_text
from app.extraction.parsed import Line, Page
from app.extraction.parsers import parse_file
from app.extraction.router import Router
from app.samples import ld1042, write_scans


@pytest.fixture(scope="module")
def scans(tmp_path_factory):
    return {p.name: p.read_bytes() for p in write_scans(tmp_path_factory.mktemp("scans"))}


@pytest.fixture(scope="module")
def pod_doc(scans):
    return parse_file("LD-1042_scan_pod.jpg", scans["LD-1042_scan_pod.jpg"])


def test_scan_pod_is_read_by_rapidocr(pod_doc):
    assert pod_doc.parser == "rapidocr" and not pod_doc.needs_ocr
    text = pod_doc.text
    assert "LD-1042" in text and "2 cartons damaged" in text and "12/14/2026" in text


def test_lines_keep_labels_and_values_together_in_reading_order(pod_doc):
    texts = [ln.text for ln in pod_doc.pages[0].lines]
    i_in = next(i for i, t in enumerate(texts) if t.startswith("Time in:"))
    i_out = next(i for i, t in enumerate(texts) if t.startswith("Time out:"))
    assert texts[i_in] == "Time in:  08:00"  # label + value on one line, a column gap between them
    assert i_in < i_out  # top to bottom
    assert all(ln.box is not None and 0 <= ln.box.left < ln.box.right <= 1 for ln in pod_doc.pages[0].lines)


def test_rotation_is_estimated(scans, pod_doc):
    assert pod_doc.pages[0].angle == pytest.approx(-3.0, abs=1.0)  # the scan was tilted -3 degrees
    photo = parse_file("x.png", scans["LD-1042_scan_detention_receipt.png"])
    assert photo.pages[0].angle == pytest.approx(-4.0, abs=1.0)


def test_estimate_angle_from_box_slopes():
    slope = math.tan(math.radians(5))  # top edges rising to the right = counter-clockwise
    quads = [[(0, 100), (300, 100 - 300 * slope), (300, 130 - 300 * slope), (0, 130)]]
    assert estimate_angle(quads) == pytest.approx(5.0, abs=0.01)


def test_image_only_pdf_goes_through_ocr_and_rules_read_it(scans):
    doc = parse_file("LD-1042_scan_rate_confirmation.pdf", scans["LD-1042_scan_rate_confirmation.pdf"])
    assert doc.parser == "pypdf+rapidocr"  # pypdf found no text layer, OCR filled the page
    assert any("no text layer" in w or "poor text" in w for w in doc.warnings)
    ex = extract(doc, "rate_confirmation", mode="rules")
    rc = ex.records[0]
    truth = ld1042().rate_con
    assert (rc.load_id, rc.linehaul, rc.detention_rate_per_hour) == (truth.load_id, 2400.0, 75.0)
    assert ex.fields["linehaul"].evidence.quote == "Linehaul rate:  $2,400.00"


def test_rows_and_column_gaps():
    words = [Word("Load #:", 0.99, 10, 100, 80, 120), Word("LD-1042", 0.99, 300, 104, 380, 124),
             Word("Top", 0.99, 10, 40, 50, 60)]
    rows = group_rows(words)
    assert [row_text(r) for r in rows] == ["Top", "Load #:  LD-1042"]


def test_poor_pages():
    good = Page(number=1, lines=[Line(page=1, number=1, text="Linehaul rate: $2,400.00", confidence=0.95)])
    weak = Page(number=1, lines=[Line(page=1, number=1, text="Linehaul rate: $2,400.00", confidence=0.4)])
    assert poor_reason(good) is None
    assert "mean OCR confidence" in poor_reason(weak)
    assert poor_reason(Page(number=1, needs_ocr=True)) == "no text found"


def _vlm_client(calls: list) -> LLMClient:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append(body)
        reply = {"pages": [{"page": 1, "lines": [
            {"text": "Load #:  LD-1042", "confidence": 0.95},
            {"text": "Detention charge:  $350.00", "confidence": 0.9},
            {"text": "Hours at receiver:  6", "confidence": 0.4}]}]}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(reply)}}],
                                         "usage": {"prompt_tokens": 1500, "completion_tokens": 60, "cost": 0.002}})

    return LLMClient(api_key="test", model="test", transport=httpx.MockTransport(handler))


def test_poor_ocr_routes_to_vlm(monkeypatch, tmp_path):
    """A nearly blank 'photo' gives poor OCR → the (fake) vision model reads it instead."""
    img = Image.new("RGB", (800, 600), (120, 120, 120))
    path = tmp_path / "photo.png"
    img.save(path)
    calls: list = []
    monkeypatch.setattr(vlm, "TEST_CLIENT", _vlm_client(calls))
    doc = parse_file("photo.png", path.read_bytes())
    assert len(calls) == 1
    content = calls[0]["messages"][0]["content"]
    assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert doc.parser == "rapidocr+vlm"
    assert doc.pages[0].lines[0].text == "Load #:  LD-1042"
    ex = extract(doc, "detention_receipt", mode="rules")
    assert ex.records[0].amount == 350.0
    assert any(e.startswith("check: hours_claimed") for e in ex.errors)  # VLM was unsure of that line


def test_vlm_never_runs_in_tests_without_a_fake(tmp_path):
    img = Image.new("RGB", (400, 300), (120, 120, 120))
    path = tmp_path / "blank.png"
    img.save(path)
    doc = parse_file("blank.png", path.read_bytes())
    assert doc.needs_ocr
    assert any("vlm is disabled inside tests" in w for w in doc.warnings)


def test_vlm_batches_five_pages_per_call(monkeypatch):
    calls: list = []
    monkeypatch.setattr(vlm, "page_images", lambda data, pages, dpi: {
        n: Image.new("RGB", (50, 50), "white") for n in range(1, 8)})
    pages, cost = vlm.vlm_pages(b"%PDF fake", None, _vlm_client(calls))
    assert [len(c["messages"][0]["content"]) - 1 for c in calls] == [5, 2]  # images per call
    assert len(pages) == 7 and cost == pytest.approx(0.004)


def test_page_images_of_a_pdf(scans):
    imgs = page_images(scans["LD-1042_scan_rate_confirmation.pdf"])
    assert list(imgs) == [1] and imgs[1].size[0] > 1000


def test_router_keeps_free_parsers_first_unless_they_keep_failing(tmp_path):
    def parse_rapidocr(f, d): ...
    def parse_vlm(f, d): ...
    r = Router(tmp_path / "stats.json")
    chain = [parse_rapidocr, parse_vlm]
    for _ in range(3):
        r.record("image", "rapidocr", False)
        r.record("image", "vlm", True, 0.9, 2.0, 0.002)
    assert r.order("image", chain) == chain  # 3 failures: too few to judge
    for _ in range(3):
        r.record("image", "rapidocr", False)
    assert r.order("image", chain) == [parse_vlm, parse_rapidocr]  # free, but keeps failing
    again = Router(tmp_path / "stats.json")  # stats survive a restart
    row = next(x for x in again.table() if x["parser"] == "vlm")
    assert row["tries"] == 3 and row["success_rate"] == 1.0 and row["cost_usd"] == pytest.approx(0.006)
