"""Demo data: five SYNTHETIC loads, pushed through the REAL pipeline (parse, extract, rules).

    reset_demo(store)
      ├─ LD-1042  samples.write_files()   OSD_NOTED + DETENTION_OVERCLAIMED
      ├─ LD-1043  rate con + lumper only  POD_MISSING
      ├─ LD-1044  everything in order     ready to bill
      ├─ LD-1045  lumper $325, cap $200   LUMPER_OVER_CAP
      ├─ LD-1046  POD not signed          POD_UNSIGNED
      └─ loads.csv  one TMS row per load
           │
           ▼
      service.ingest(files, demo=True)   (the same code path as a real upload)

All companies, people and numbers are made up; every PDF is stamped "SYNTHETIC SAMPLE".
"""

from __future__ import annotations

import csv
import io
import tempfile
from dataclasses import dataclass
from pathlib import Path

from app import samples
from app.api import service
from app.store import Store


@dataclass
class DemoLoad:
    load_id: str
    customer: str
    carrier: str
    dispatcher: str  # "Name  (555) 010-1234  email"
    carrier_linehaul: float
    customer_linehaul: float
    lumper_cap: float = 250.0
    lumper: float | None = None  # lumper receipt amount, None = no receipt
    pod: bool = True
    signed: bool = True
    times: tuple[str, str] = ("09:00", "10:30")
    delivered: str = "12/15/2026"


EXTRA = [
    DemoLoad("LD-1043", "Lakeshore Market Co", "Bluebonnet Freight LLC",
             "Dana Ortiz  (555) 010-2210  ops@bluebonnet.example", 1850.0, 2200.0, lumper=150.0, pod=False),
    DemoLoad("LD-1044", "Harbor Home Goods Inc", "Summit Ridge Transport LLC",
             "Marcus Lee  (555) 010-3388  dispatch@summitridge.example", 2100.0, 2525.0),
    DemoLoad("LD-1045", "Ridgeway Grocers Inc", "Copper State Logistics LLC",
             "Priya Natarajan  (555) 010-5521  loads@copperstate.example", 1975.0, 2350.0,
             lumper_cap=200.0, lumper=325.0),
    DemoLoad("LD-1046", "Lakeshore Market Co", "Granite Peak Hauling LLC",
             "Tom Reyes  (555) 010-6643  dispatch@granitepeak.example", 2650.0, 3100.0, signed=False),
]


def _pdf_bytes(pdf) -> bytes:
    return bytes(pdf.output())


def _rate_con(d: DemoLoad) -> bytes:
    pdf = samples._page("RATE CONFIRMATION")
    samples._rows(pdf, [
        ("Broker:", samples.BROKER),
        ("Carrier:", d.carrier),
        ("Load #:", d.load_id),
        ("Linehaul rate:", f"${d.carrier_linehaul:,.2f}"),
        ("Detention:", "$75.00/hr after 2 hrs free"),
        ("Lumper:", f"Reimbursed with receipt, max ${d.lumper_cap:,.2f}"),
        ("Dispatcher:", d.dispatcher),
    ])
    return _pdf_bytes(pdf)


def _pod(d: DemoLoad) -> bytes:
    pdf = samples._page("BILL OF LADING / PROOF OF DELIVERY")
    samples._rows(pdf, [
        ("Load #:", d.load_id),
        ("Consignee:", f"{d.customer} DC"),
        ("Pieces:", "20 cartons"),
        ("Delivered:", d.delivered),
        ("Time in:", d.times[0]),
        ("Time out:", d.times[1]),
        ("Pieces received:", "20"),
        ("Exceptions (OS&D):", "None"),
        ("Receiver signature:", "M. Chen (signed)" if d.signed else "____________"),
    ])
    return _pdf_bytes(pdf)


def _lumper(d: DemoLoad) -> bytes:
    pdf = samples._page("LUMPER RECEIPT")
    samples._rows(pdf, [
        ("Facility:", f"{d.customer} DC"),
        ("Date:", d.delivered),
        ("Reference / Load #:", d.load_id),
        ("Amount paid:", f"${d.lumper:,.2f}"),
    ])
    return _pdf_bytes(pdf)


def _csv(ld1042_row: list[str]) -> bytes:
    """The TMS export: LD-1042's row from samples, plus one row per extra load."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["load_id", "customer", "status", "delivery_date", "carrier_linehaul", "customer_linehaul",
                "customer_detention_free_hours", "customer_detention_rate_per_hour", "customer_pays_lumper"])
    w.writerow(ld1042_row)
    for d in EXTRA:
        month, day, year = d.delivered.split("/")
        w.writerow([d.load_id, d.customer, "delivered", f"{year}-{month}-{day}", d.carrier_linehaul,
                    d.customer_linehaul, 2.0, 85.0, "yes"])
    return buf.getvalue().encode()


def demo_files() -> dict[str, bytes]:
    """All demo files as {filename: bytes}."""
    files: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory() as tmp:
        for path in samples.write_files(Path(tmp)):
            files[path.name] = path.read_bytes()
    rows = list(csv.reader(io.StringIO(files.pop("loads.csv").decode())))
    for d in EXTRA:
        files[f"{d.load_id}_rate_confirmation.pdf"] = _rate_con(d)
        if d.pod:
            files[f"{d.load_id}_pod.pdf"] = _pod(d)
        if d.lumper is not None:
            files[f"{d.load_id}_lumper_receipt.pdf"] = _lumper(d)
    files["loads.csv"] = _csv(rows[1])
    return files


def reset_demo(store: Store) -> dict:
    """Wipe the store and load the synthetic demo loads. Returns a BatchSummary."""
    store.clear()
    return service.ingest(store, demo_files(), demo=True, actor="system:demo")
