"""Extraction: label rules on our layout, the LLM gap-filler (faked), the quote check, and
the full pipeline from files to the two LD-1042 exceptions."""

import json
from datetime import date, datetime, time

import httpx
import pytest

from app.extraction.clients import LLMClient
from app.extraction.extract import extract, locate, to_date, to_free_hours, to_rate_per_hour, to_time
from app.extraction.parsers import parse_file
from app.pipeline import process
from app.samples import ld1042, write_files, write_files_b


@pytest.fixture(scope="module")
def files_a(tmp_path_factory):
    return {p.name: p.read_bytes() for p in write_files(tmp_path_factory.mktemp("a"))}


@pytest.fixture(scope="module")
def files_b(tmp_path_factory):
    return {p.name: p.read_bytes() for p in write_files_b(tmp_path_factory.mktemp("b"))}


def fake_llm(fields: dict) -> LLMClient:
    reply = json.dumps({"fields": fields})
    return LLMClient(api_key="test", model="test", transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"choices": [{"message": {"content": reply}}],
                                            "usage": {"prompt_tokens": 500, "completion_tokens": 80,
                                                      "cost": 0.0004}})))


@pytest.mark.parametrize("text,expected", [
    ("12/14/2026", date(2026, 12, 14)), ("12/14/26", date(2026, 12, 14)),
    ("2026-12-14", date(2026, 12, 14)), ("Dec 14, 2026", date(2026, 12, 14)),
])
def test_dates(text, expected):
    assert to_date(text) == expected


def test_times_and_terms():
    assert to_time("2:00 PM") == time(14, 0)
    assert to_time("08:00") == time(8, 0)
    assert to_rate_per_hour("$75.00/hr after 2 hrs free") == 75.0
    assert to_free_hours("$75.00/hr after 2 hrs free") == 2.0


def test_rules_read_layout_a_exactly(files_a):
    truth = ld1042()
    for name, dt, expected in [
        ("LD-1042_rate_confirmation.pdf", "rate_confirmation", truth.rate_con),
        ("LD-1042_pod.pdf", "pod", truth.pod),
        ("LD-1042_lumper_receipt.pdf", "lumper_receipt", truth.lumper[0]),
        ("LD-1042_detention_receipt.pdf", "detention_receipt", truth.detention[0]),
    ]:
        ex = extract(parse_file(name, files_a[name]), dt, mode="rules")
        assert ex.errors == [], (name, ex.errors)
        assert ex.records[0] == expected, name
        assert all(f.evidence is not None for f in ex.fields.values())  # every value has proof


def test_csv_rows(files_a):
    ex = extract(parse_file("loads.csv", files_a["loads.csv"]), "load_csv")
    assert ex.records == [ld1042().record]


def test_llm_fills_only_missing_fields_and_quotes_are_checked(files_b):
    doc = parse_file("b_pod.pdf", files_b["LD-1042_b_pod.pdf"])
    llm = fake_llm({
        "arrived_at": {"value": "08:00", "quote": "Arrival 8:00 AM"},
        "departed_at": {"value": "14:00", "quote": "Departure 2:00 PM"},
        "load_id": {"value": "LD-1042", "quote": "Shipment ref LD-1042"},
        "receiver_signed": {"value": True, "quote": "Signed by receiver: J. Alvarez"},
        "osd_notes": {"value": "2 ctns crushed", "quote": "2 ctns crushed"},
        "pieces_expected": {"value": 24, "quote": "Qty shipped 24 ctns"},
        "pieces_delivered": {"value": 24, "quote": "Qty received 24 ctns"},
        "delivery_date": {"value": "2026-12-14", "quote": "Date: 12/14/26"},
    })
    ex = extract(doc, "pod", mode="rules+llm", client=llm)
    pod = ex.records[0]
    assert pod.arrived_at == datetime(2026, 12, 14, 8, 0)
    assert pod.departed_at == datetime(2026, 12, 14, 14, 0)
    assert pod.osd_notes and pod.receiver_signed
    assert ex.fields["arrived_at"].source == "llm"  # rules don't know "Arrival", so the LLM filled it
    assert ex.cost_usd == pytest.approx(0.0004)


def test_invented_quote_is_rejected(files_b):
    doc = parse_file("b_det.pdf", files_b["LD-1042_b_detention_receipt.pdf"])
    llm = fake_llm({"amount": {"value": 300.0, "quote": "Detention approved: $300.00"},  # not in the doc
                    "load_id": {"value": "LD-1042", "quote": "Your reference LD-1042"}})
    ex = extract(doc, "detention_receipt", mode="llm", client=llm)
    assert "amount" not in ex.fields
    assert any("quote not found" in e for e in ex.errors)
    assert ex.records == []  # amount is required, so no DetentionReceipt is built


def test_locate():
    doc = parse_file("n.txt", b"Load #: LD-1042\nTime in:   08:00\n")
    assert locate(doc, "time in: 08:00").line == 2  # case and spacing don't matter
    assert locate(doc, "Time in: 09:00") is None


def test_pipeline_files_to_exceptions(files_a):
    result = process(files_a, scope="keyword", mode="rules")
    assert result.dropped == [] and result.unassigned == []
    [load] = result.loads
    assert load.load_id == "LD-1042"
    assert sorted(e.code for e in load.exceptions) == ["DETENTION_OVERCLAIMED", "OSD_NOTED"]
    assert load.customer_total == 3370 and load.carrier_total == 2880
    assert result.cost_usd == 0


def test_pipeline_drops_out_of_scope(files_a):
    files = dict(files_a)
    files["menu.txt"] = b"Margherita pizza $12\nPepperoni pizza $14\n"
    assert process(files).dropped == ["menu.txt"]


def test_to_money_reads_ocr_dot_for_comma():
    from app.extraction.extract import to_money

    assert to_money("Linehaul rate:  $2,100.00") == 2100.0
    assert to_money("Linehaul rate:  $2.100.00") == 2100.0  # OCR read the comma as a dot (B2 rough photo)
    assert to_money("$1,234,567.89") == 1234567.89
    assert to_money("$1.234.567.89") == 1234567.89
    assert to_money("$75.00/hr after 2 hrs free") == 75.0
    assert to_money("TOTAL DUE PAID: 180.00 (card)") == 180.0
    assert to_money("$2,100") == 2100.0
    assert to_money("6") == 6.0
    assert to_money("no amount") is None
