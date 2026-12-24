"""verify.py: a value is kept only if its own quote supports it (the Receipt idea)."""

import json
from datetime import date, datetime, time

import httpx

from app.extraction.clients import LLMClient
from app.extraction.extract import extract
from app.extraction.parsed import Line, Page, ParsedDoc
from app.extraction.parsers import parse_file
from app.extraction.verify import date_spellings, numbers_in, times_in, verify_field


def test_money_ignores_dollar_signs_commas_and_cents():
    assert verify_field("money", 2400.0, "Linehaul rate:  $2,400.00").ok
    assert verify_field("money", 2400, "USD 2400").ok
    assert not verify_field("money", 300.0, "Detention charge: $350.00").ok
    assert numbers_in("$75.00/hr after 2 hrs") == [75.0, 2.0]


def test_dates_in_any_common_format():
    d = date(2026, 12, 14)
    for quote in ["Delivered: 12/14/2026", "Date: 12/14/26", "Service date 2026-12-14",
                  "deliver Dec 14, 2026", "Pick up 14-Dec-2026"]:
        assert verify_field("date", d, quote).ok, quote
    assert not verify_field("date", d, "Delivered: 12/15/2026").ok
    assert "12/4/2026" in date_spellings(date(2026, 12, 4))  # no zero padding is common too


def test_times_12_and_24_hour():
    assert verify_field("time", time(14, 0), "Departure 2:00 PM").ok
    assert verify_field("time", time(8, 0), "Time in:  08:00").ok
    assert verify_field("time", datetime(2026, 12, 14, 14, 0), "Time out: 14:00").ok
    assert not verify_field("time", time(15, 0), "Departure 2:00 PM").ok
    assert times_in("in 8:00 am, out 2:00 p.m.") == [time(8, 0), time(14, 0)]


def test_bools_need_a_supporting_word():
    assert verify_field("bool", True, "Receiver signature: J. Alvarez (signed)", name="receiver_signed").ok
    assert not verify_field("bool", True, "Consignee: Ridgeway DC #4", name="receiver_signed").ok
    assert not verify_field("bool", True, "Lumper: not reimbursable", name="lumper_reimbursable").ok
    assert verify_field("bool", False, "anything", name="receiver_signed").ok  # "no" needs no proof


def test_text_ids_phones_emails():
    assert verify_field("text", "LD-1042", "Shipment ref LD 1042", name="load_id").ok
    assert not verify_field("text", "LD-1043", "Shipment ref LD-1042", name="load_id").ok
    assert verify_field("text", "(555) 010-4477", "Chris Malone, 555-010-4477", name="dispatcher_phone").ok
    assert verify_field("text", "Ridgeway DC #4, Dallas TX", "Facility:  Ridgeway DC #4, DallasTX").ok
    assert not verify_field("text", "Acme Logistics", "Carrier: Prairie Line Carriers LLC").ok


def test_low_ocr_confidence_is_flagged_not_rejected():
    c = verify_field("money", 180.0, "Amount paid: $180.00", confidence=0.42)
    assert c.ok and "needs human check" in c.flag
    assert verify_field("money", 180.0, "Amount paid: $180.00", confidence=0.9).flag is None
    assert verify_field("money", None, "").ok  # nothing claimed


def _fake_llm(fields: dict) -> LLMClient:
    reply = json.dumps({"fields": fields})
    return LLMClient(api_key="test", model="test", transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"choices": [{"message": {"content": reply}}], "usage": {"cost": 0}})))


def test_extract_rejects_a_real_quote_with_a_wrong_value():
    doc = parse_file("det.txt", b"Load #: LD-1042\nAccessorial: detention ... $350.00\n")
    llm = _fake_llm({"amount": {"value": 300.0, "quote": "Accessorial: detention ... $350.00"}})
    ex = extract(doc, "detention_receipt", mode="rules+llm", client=llm)
    assert "amount" not in ex.fields
    assert any(e.startswith("verify: amount") for e in ex.errors)


def test_extract_flags_low_confidence_ocr_lines():
    lines = [Line(page=1, number=1, text="Load #:  LD-1042", confidence=0.95),
             Line(page=1, number=2, text="Detention charge:  $350.00", confidence=0.41),
             Line(page=1, number=3, text="Hours at receiver:  6", confidence=0.9)]
    doc = ParsedDoc(filename="d.png", file_type="image", parser="rapidocr", pages=[Page(number=1, lines=lines)])
    ex = extract(doc, "detention_receipt", mode="rules")
    assert ex.records and ex.records[0].amount == 350.0  # kept...
    assert any(e.startswith("check: amount") for e in ex.errors)  # ...but a person must look


def test_verify_accepts_ocr_dot_for_comma():
    from app.extraction.verify import check_number, numbers_in

    assert numbers_in("Linehaul rate: $2.100.00") == [2100.0]
    assert check_number(2100.0, "Linehaul rate:  $2.100.00").ok
    assert not check_number(2.1, "Linehaul rate:  $2.100.00").ok
