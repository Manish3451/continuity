"""Each parser gets a real file, made on the fly, and must return a ParsedDoc we can use."""

import io

import pandas as pd
import pytest
from fpdf import FPDF

from app.extraction.parsers import ParseError, parse_file
from app.samples import write_files


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    return {p.name: p.read_bytes() for p in write_files(tmp_path_factory.mktemp("samples"))}


def test_text_pdf_is_read_natively(samples):
    doc = parse_file("LD-1042_pod.pdf", samples["LD-1042_pod.pdf"])
    assert doc.parser == "pypdf"
    assert not doc.needs_ocr
    assert "2 cartons damaged" in doc.text
    first = doc.pages[0].lines[0]
    assert (first.page, first.number) == (1, 1)  # every line knows where it came from


def test_scanned_pdf_is_flagged_for_ocr():
    pdf = FPDF()
    pdf.add_page()  # a page with no text layer, like a scan
    doc = parse_file("scan.pdf", bytes(pdf.output()))
    assert doc.needs_ocr
    assert any("llmwhisperer is not configured" in w for w in doc.warnings)


def test_image_needs_ocr():
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 20
    doc = parse_file("pod_photo.png", png)
    assert doc.needs_ocr and doc.file_type == "image"


def test_csv_becomes_table_and_lines(samples):
    doc = parse_file("loads.csv", samples["loads.csv"])
    assert doc.tables[0].to_frame().loc[0, "load_id"] == "LD-1042"
    assert "customer_linehaul: 2850.0" in doc.text


def test_xlsx():
    buf = io.BytesIO()
    pd.DataFrame({"load_id": ["LD-1042"], "status": ["delivered"]}).to_excel(buf, index=False)
    doc = parse_file("loads.xlsx", buf.getvalue())
    assert doc.parser == "pandas"
    assert doc.tables[0].rows == [["load_id", "status"], ["LD-1042", "delivered"]]


def test_docx():
    import docx

    d = docx.Document()
    d.add_paragraph("Lumper receipt for load LD-1042")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Amount", "Date"
    t.cell(1, 0).text, t.cell(1, 1).text = "$180.00", "12/14/2026"
    buf = io.BytesIO()
    d.save(buf)
    doc = parse_file("lumper.docx", buf.getvalue())
    assert "LD-1042" in doc.text and "$180.00" in doc.text
    assert doc.tables[0].rows[1] == ["$180.00", "12/14/2026"]


def test_txt():
    doc = parse_file("note.txt", b"Detention 6 hrs\n\nLoad LD-1042\n")
    assert [line.text for line in doc.pages[0].lines] == ["Detention 6 hrs", "Load LD-1042"]


def test_pdf_with_wrong_extension_is_still_a_pdf(samples):
    doc = parse_file("renamed.txt", samples["LD-1042_pod.pdf"])
    assert doc.file_type == "pdf"


def test_old_doc_needs_paid_parser():
    with pytest.raises(ParseError, match="llamaparse is not configured"):
        parse_file("old.doc", b"\xd0\xcf\x11\xe0 some word file")


def test_unknown_type_rejected():
    with pytest.raises(ParseError, match="unsupported"):
        parse_file("song.mp3", b"ID3")
