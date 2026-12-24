"""Redaction of real documents (scripts/redact.py), tested on SYNTHETIC text only.

No OCR model and no API is needed here: images are tested with hand-made word boxes.
"""

import csv
import io
import json

from fpdf import FPDF
from PIL import Image
from pypdf import PdfReader

from scripts.redact import MAP_NAME, STAMP, Redactor, column_role, find_csv, redact_csv, redact_dir, span_polys

RATE_CON = """RATE CONFIRMATION
Broker: Sample Freight Brokerage LLC
Carrier: Prairie Line Carriers LLC
Load #: LD-1042
Pickup: Ridgeway Supply, Memphis TN  12/13/2026
Linehaul rate: $2,400.00
Detention: $75.00/hr after 2 hrs free
Dispatcher: Chris Malone  (555) 010-4477  dispatch@prairieline.example
Remit address: 1200 Commerce St, Suite 4
Pieces: 24 cartons   Time in: 08:00   Time out: 14:00
"""


def redact(text: str) -> tuple[str, Redactor]:
    r = Redactor()
    r.find(text)
    r.find_loose(text)
    return r.apply(text), r


def test_sensitive_strings_are_replaced():
    out, _ = redact(RATE_CON)
    for secret in ["Sample Freight", "Prairie Line", "Chris", "Malone", "010-4477", "prairieline",
                   "1200 Commerce", "Ridgeway Supply"]:
        assert secret not in out, secret
    assert "Carrier: Carrier A" in out
    assert "Broker: Broker A" in out
    assert "Dispatcher: Person A" in out
    assert "(555) 000-0001" in out and "person1@redacted.example" in out
    assert "[ADDRESS 1]" in out


def test_money_dates_times_ids_and_counts_are_kept():
    out, _ = redact(RATE_CON)
    for keep in ["LD-1042", "$2,400.00", "$75.00/hr", "12/13/2026", "08:00", "14:00", "24 cartons", "2 hrs free"]:
        assert keep in out, keep


def test_same_string_same_placeholder_across_documents():
    r = Redactor()
    pod = "Carrier: Prairie Line Carriers LLC\nReceiver signature: M. Chen (signed)\n"
    r.find(RATE_CON)
    r.find(pod)
    a, b = r.apply(RATE_CON), r.apply(pod)
    assert "Carrier: Carrier A" in a and "Carrier: Carrier A" in b
    assert "Receiver signature: Person B (signed)" in b
    # a first name alone, and odd spacing or capitals from OCR, get the same placeholder
    assert r.apply("Hi Chris, thanks") == "Hi Person A, thanks"
    assert r.apply("PRAIRIE LINE CARRIERS LLC") == "Carrier A"
    assert r.apply("Prairie Line CarriersLLC") == "Carrier A"


def test_glued_ocr_text_still_redacts_and_keeps_the_date():
    r = Redactor()
    r.find("Dispatcher:  Chris Malone(555) 010-4477dispatch@prairieline.example\n"
           "Shipper:  Ridgeway Supply, Memphis TN12/13/2026")
    out = r.apply("Shipper:  Ridgeway Supply, Memphis TN12/13/2026")
    assert "Ridgeway" not in out and "12/13/2026" in out
    assert "Malone" not in r.apply("Chris Malone(555) 010-4477")


def test_empty_and_placeholder_values_are_left_alone():
    out, r = redact("Receiver signature: ____________\nDriver: N/A\nCarrier: Carrier A\n")
    assert out == "Receiver signature: ____________\nDriver: N/A\nCarrier: Carrier A\n"
    assert r.mapping == {}


def test_a_long_load_number_is_not_a_phone():
    out, _ = redact("Load #: 5550104477\nPhone: 555 010 4477\n")
    assert "Load #: 5550104477" in out
    assert "Phone: (555) 000-0001" in out


def test_csv_columns_by_name_money_columns_untouched():
    data = (b"load_id,customer,carrier_linehaul,dispatcher_phone,driver\n"
            b"LD-1042,Ridgeway Grocers Inc,2400.0,(555) 010-4477,Sam Fox\n")
    assert column_role("carrier_linehaul") is None and column_role("customer") == "Customer"
    r = Redactor()
    find_csv(r, data)
    rows = list(csv.reader(io.StringIO(redact_csv(r, data).decode())))
    assert rows[0][0] == "load_id"
    assert rows[1] == ["LD-1042", "Customer A", "2400.0", "(555) 000-0001", "Person A"]


def test_span_polys_cover_only_the_matched_part_of_a_word_box():
    # one OCR box "Malone(555)" from x=100 to x=210 (11 characters, 10 px each), level
    quad = [(100, 50), (210, 50), (210, 70), (100, 70)]
    (poly,) = span_polys([(0, 6)], [(0, 11)], [quad])  # "Malone"
    xs = [x for x, _ in poly]
    assert min(xs) == 100 and 160 <= max(xs) <= 166  # covers 6 chars plus half a char, not the "(555)"


def test_redact_dir_text_pdf_and_map(tmp_path):
    src, out = tmp_path / "in", tmp_path / "out"
    src.mkdir()
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    for line in RATE_CON.splitlines():
        pdf.cell(0, 6, line, new_x="LMARGIN", new_y="NEXT")
    (src / "Prairie_Line_Carriers_LLC_rate_con.pdf").write_bytes(bytes(pdf.output()))
    (src / "notes.docx").write_bytes(b"skip me")
    redact_dir(src, out, log=lambda *_: None)

    files = sorted(p.name for p in out.iterdir())
    assert files == ["Carrier_A_rate_con.pdf", MAP_NAME]  # the file name is redacted too; .docx skipped
    text = "\n".join(p.extract_text() for p in PdfReader(out / "Carrier_A_rate_con.pdf").pages)
    assert STAMP in text and "Prairie" not in text and "Malone" not in text
    assert "$2,400.00" in text and "LD-1042" in text
    saved = json.loads((out / MAP_NAME).read_text())
    assert "Never commit" in saved["WARNING"]
    assert {"original": "Chris Malone", "placeholder": "Person A", "kind": "Person"} in saved["mapping"]


def test_clean_image_drops_exif():
    from scripts.redact import clean_image

    img = Image.new("RGB", (20, 20), "white")
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"  # camera make
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif)
    out = io.BytesIO()
    clean_image(Image.open(io.BytesIO(buf.getvalue()))).save(out, format="JPEG")
    assert not Image.open(io.BytesIO(out.getvalue())).getexif()
