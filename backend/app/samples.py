"""SYNTHETIC sample load LD-1042: the five documents, as data (the answer key) and as files.

All companies, people and numbers are made up. Every file is stamped "SYNTHETIC SAMPLE".

The story of LD-1042:
    carrier pay   : linehaul $2,400, detention $75/h after 2 free hours, lumper reimbursed
    customer bill : linehaul $2,850, detention $85/h after 2 free hours, lumper at cost
    at receiver   : in 08:00, out 14:00 → 6 h → 4 billable hours
    POD           : signed, "2 cartons damaged"                    → OSD_NOTED
    lumper        : $180, same day                                 → fine
    detention     : carrier claims $350, allowed 4 × $75 = $300    → DETENTION_OVERCLAIMED
"""

from __future__ import annotations

import csv
from datetime import date, datetime
from pathlib import Path

from fpdf import FPDF

from app.models import POD, DetentionReceipt, LoadBundle, LoadRecord, LumperReceipt, RateCon

LOAD_ID = "LD-1042"
DELIVERY = date(2026, 12, 14)

BROKER = "Sample Freight Brokerage LLC"
CARRIER = "Prairie Line Carriers LLC"
CUSTOMER = "Ridgeway Grocers Inc"
RECEIVER = "Ridgeway DC #4, Dallas TX"
SHIPPER = "Ridgeway Supply, Memphis TN"


def ld1042() -> LoadBundle:
    """The answer key: what perfect extraction of the five files would return."""
    return LoadBundle(
        load_id=LOAD_ID,
        record=LoadRecord(
            load_id=LOAD_ID, customer=CUSTOMER, status="delivered", delivery_date=DELIVERY,
            carrier_linehaul=2400.00, customer_linehaul=2850.00,
            customer_detention_free_hours=2, customer_detention_rate_per_hour=85.00,
            customer_pays_lumper=True,
        ),
        rate_con=RateCon(
            load_id=LOAD_ID, carrier_name=CARRIER, linehaul=2400.00,
            detention_free_hours=2, detention_rate_per_hour=75.00,
            lumper_reimbursable=True, lumper_max=250.00,
            dispatcher_name="Chris Malone", dispatcher_phone="(555) 010-4477",
            dispatcher_email="dispatch@prairieline.example",
        ),
        pod=POD(
            load_id=LOAD_ID, delivery_date=DELIVERY,
            arrived_at=datetime(2026, 12, 14, 8, 0), departed_at=datetime(2026, 12, 14, 14, 0),
            receiver_signed=True, pieces_expected=24, pieces_delivered=24,
            osd_notes="2 cartons damaged",
        ),
        lumper=[LumperReceipt(load_id=LOAD_ID, amount=180.00, date=DELIVERY, facility=RECEIVER)],
        detention=[DetentionReceipt(load_id=LOAD_ID, amount=350.00, hours_claimed=6)],
    )


# ---------- writing the files ----------


def _page(title: str) -> FPDF:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_text_color(180, 0, 0)
    pdf.cell(0, 5, "SYNTHETIC SAMPLE - NOT A REAL DOCUMENT", new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0, 0, 0)
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 12, title, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 11)
    return pdf


def _rows(pdf: FPDF, rows: list[tuple[str, str]]) -> None:
    for label, value in rows:
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(60, 8, label)
        pdf.set_font("Helvetica", "", 11)
        pdf.cell(0, 8, value, new_x="LMARGIN", new_y="NEXT")


def write_files(out_dir: Path) -> list[Path]:
    """Write the 5 sample files for LD-1042 and return their paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    b = ld1042()
    rc, pod, lum, det, rec = b.rate_con, b.pod, b.lumper[0], b.detention[0], b.record
    paths = []

    pdf = _page("RATE CONFIRMATION")
    _rows(pdf, [
        ("Broker:", BROKER),
        ("Carrier:", rc.carrier_name),
        ("Load #:", rc.load_id),
        ("Pickup:", f"{SHIPPER}  12/13/2026"),
        ("Delivery:", f"{RECEIVER}  12/14/2026"),
        ("Linehaul rate:", f"${rc.linehaul:,.2f}"),
        ("Detention:", f"${rc.detention_rate_per_hour:,.2f}/hr after {rc.detention_free_hours:g} hrs free"),
        ("Lumper:", f"Reimbursed with receipt, max ${rc.lumper_max:,.2f}"),
        ("Dispatcher:", f"{rc.dispatcher_name}  {rc.dispatcher_phone}  {rc.dispatcher_email}"),
    ])
    pdf.ln(6)
    pdf.multi_cell(0, 6, "Carrier must send signed POD within 24 hours of delivery. "
                         "Accessorials are paid only with supporting receipts.")
    paths.append(out_dir / f"{LOAD_ID}_rate_confirmation.pdf")
    pdf.output(str(paths[-1]))

    pdf = _page("BILL OF LADING / PROOF OF DELIVERY")
    _rows(pdf, [
        ("Load #:", pod.load_id),
        ("Shipper:", SHIPPER),
        ("Consignee:", RECEIVER),
        ("Pieces:", f"{pod.pieces_expected} cartons"),
        ("Delivered:", pod.delivery_date.strftime("%m/%d/%Y")),
        ("Time in:", pod.arrived_at.strftime("%H:%M")),
        ("Time out:", pod.departed_at.strftime("%H:%M")),
        ("Pieces received:", f"{pod.pieces_delivered}"),
        ("Exceptions (OS&D):", pod.osd_notes or "None"),
        ("Receiver signature:", "J. Alvarez (signed)" if pod.receiver_signed else "____________"),
    ])
    paths.append(out_dir / f"{LOAD_ID}_pod.pdf")
    pdf.output(str(paths[-1]))

    pdf = _page("LUMPER RECEIPT")
    _rows(pdf, [
        ("Facility:", lum.facility),
        ("Date:", lum.date.strftime("%m/%d/%Y")),
        ("Reference / Load #:", lum.load_id),
        ("Service:", "Unload 24 cartons"),
        ("Amount paid:", f"${lum.amount:,.2f}"),
    ])
    paths.append(out_dir / f"{LOAD_ID}_lumper_receipt.pdf")
    pdf.output(str(paths[-1]))

    pdf = _page("DETENTION INVOICE")
    _rows(pdf, [
        ("From:", CARRIER),
        ("To:", BROKER),
        ("Load #:", det.load_id),
        ("Hours at receiver:", f"{det.hours_claimed:g}"),
        ("Detention charge:", f"${det.amount:,.2f}"),
    ])
    paths.append(out_dir / f"{LOAD_ID}_detention_receipt.pdf")
    pdf.output(str(paths[-1]))

    path = out_dir / "loads.csv"
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["load_id", "customer", "status", "delivery_date", "carrier_linehaul", "customer_linehaul",
                    "customer_detention_free_hours", "customer_detention_rate_per_hour", "customer_pays_lumper"])
        w.writerow([rec.load_id, rec.customer, rec.status, rec.delivery_date.isoformat(), rec.carrier_linehaul,
                    rec.customer_linehaul, rec.customer_detention_free_hours,
                    rec.customer_detention_rate_per_hour, "yes"])
    paths.append(path)
    return paths


def _para(pdf: FPDF, text: str) -> None:
    pdf.multi_cell(0, 7, text, new_x="LMARGIN", new_y="NEXT")


def write_files_b(out_dir: Path) -> list[Path]:
    """The SAME facts as LD-1042, in a second layout: different labels, date formats, 12-hour times,
    sentences instead of label/value pairs. The label rules were NOT written for this layout,
    so it shows what happens on a document style we haven't seen."""
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []

    pdf = _page("Carrier Load Tender & Confirmation")
    _para(pdf, f"Ref: {LOAD_ID}    Issued by {BROKER}")
    _para(pdf, f"Hauler: {CARRIER}")
    _para(pdf, "Pick up 13-Dec-2026 at Ridgeway Supply, Memphis TN; deliver Dec 14, 2026 to Ridgeway DC #4.")
    _para(pdf, "Total carrier pay (all-in freight): USD 2,400.00")
    _para(pdf, "Waiting time is paid at $75.00 per hour once the first 2 hours have passed.")
    _para(pdf, "Unloading (lumper) fees are paid back up to $250.00 when a receipt is provided.")
    _para(pdf, "Dispatch contact: Chris Malone, 555-010-4477, dispatch@prairieline.example")
    paths.append(out_dir / f"{LOAD_ID}_b_rate_confirmation.pdf")
    pdf.output(str(paths[-1]))

    pdf = _page("Delivery Receipt")
    for line in [
        f"Shipment ref {LOAD_ID}",
        "Ship to: Ridgeway DC #4, Dallas TX",
        "Date: 12/14/26",
        "Arrival 8:00 AM   Departure 2:00 PM",
        "Qty shipped 24 ctns / Qty received 24 ctns",
        "Remarks: 2 ctns crushed, accepted with damage noted",
        "Signed by receiver: J. Alvarez",
    ]:
        _para(pdf, line)
    paths.append(out_dir / f"{LOAD_ID}_b_pod.pdf")
    pdf.output(str(paths[-1]))

    pdf = _page("Ridgeway DC #4 - Unloading Services")
    for line in ["Receipt no. 55120", f"PO / load: {LOAD_ID}", "Service date 2026-12-14",
                 "Unload, 24 cartons, floor loaded", "TOTAL DUE PAID: 180.00 (card)"]:
        _para(pdf, line)
    paths.append(out_dir / f"{LOAD_ID}_b_lumper_receipt.pdf")
    pdf.output(str(paths[-1]))

    pdf = _page("Invoice - Accessorial Charges")
    for line in [f"Bill to: {BROKER}", f"Your reference {LOAD_ID}",
                 "Driver waited 6 hours at consignee", "Accessorial: detention ... $350.00"]:
        _para(pdf, line)
    paths.append(out_dir / f"{LOAD_ID}_b_detention_receipt.pdf")
    pdf.output(str(paths[-1]))
    return paths


# ---------- scans and photos (E5): the same documents, as a scanner or phone would give them ----------

SCAN_DPI = 150  # a typical office-scanner setting


def _render_page(pdf_path: Path, dpi: int = SCAN_DPI):
    """First page of a PDF as a greyscale Pillow image."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        return pdf[0].render(scale=dpi / 72).to_pil().convert("L")
    finally:
        pdf.close()


def _degrade(img, angle: float, seed: int, blur: float = 0.6, background: int = 205):
    """Make a clean page look scanned: grey paper, slight rotation, blur and speckle noise.

        clean page ──▶ grey paper ──▶ rotate a few degrees ──▶ blur ──▶ noise
    """
    import random

    from PIL import Image, ImageFilter

    rng = random.Random(seed)  # same seed → same "scan", so tests are repeatable
    paper = img.point(lambda v: background + (v * (255 - background)) // 255 if v > 128 else v // 2)
    rotated = paper.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=background - 40)
    out = rotated.filter(ImageFilter.GaussianBlur(blur))
    px = out.load()
    w, h = out.size
    for _ in range(w * h // 150):  # speckles, like dust on the scanner glass
        x, y = rng.randrange(w), rng.randrange(h)
        px[x, y] = rng.choice((40, 90, 240))
    return out


def write_scans(out_dir: Path) -> list[Path]:
    """SYNTHETIC scanned / photographed versions of the four LD-1042 PDFs (layout A).

        rate confirmation → image-only PDF (no text layer, like a scanner's PDF), tilted 2°
        POD               → JPEG scan, tilted -3°
        lumper receipt    → JPEG scan, tilted 2.5°, more blur
        detention invoice → "phone photo" PNG, tilted -4°, dark table around the paper
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    clean = {p.name: p for p in write_files(out_dir / "clean")}
    paths = []

    img = _degrade(_render_page(clean[f"{LOAD_ID}_rate_confirmation.pdf"]), angle=2.0, seed=1)
    paths.append(out_dir / f"{LOAD_ID}_scan_rate_confirmation.pdf")
    img.save(paths[-1], "PDF", resolution=SCAN_DPI)

    img = _degrade(_render_page(clean[f"{LOAD_ID}_pod.pdf"]), angle=-3.0, seed=2)
    paths.append(out_dir / f"{LOAD_ID}_scan_pod.jpg")
    img.save(paths[-1], "JPEG", quality=60)

    img = _degrade(_render_page(clean[f"{LOAD_ID}_lumper_receipt.pdf"]), angle=2.5, seed=3, blur=0.9)
    paths.append(out_dir / f"{LOAD_ID}_scan_lumper_receipt.jpg")
    img.save(paths[-1], "JPEG", quality=50)

    img = _degrade(_render_page(clean[f"{LOAD_ID}_detention_receipt.pdf"]), angle=-4.0, seed=4,
                   background=225)
    from PIL import ImageOps

    img = ImageOps.expand(img, border=60, fill=70)  # the table the paper was lying on
    paths.append(out_dir / f"{LOAD_ID}_scan_detention_receipt.png")
    img.save(paths[-1], "PNG")
    return paths
