"""Whole-load eval: 10 SYNTHETIC loads → the real ingest path → did the desk decide right?

    uv run python -m eval.loads_run      # free, no AI calls; writes eval/LOADS_RUN.md

    CASES (papers + the answer, worked out BY HAND from the rules, never by running the code)
       │  make_files(case)        rate con, POD, lumper, detention PDFs + one TMS csv row
       ▼
    service.ingest(store, files)  the same code a real upload goes through (parse, scope, extract, rules)
       │
       ▼
    compare 4 things per load:   problem codes   status   held $   ready $
    a load passes only if all 4 are right.

Every company, person and number is made up; every PDF is stamped "SYNTHETIC SAMPLE".
Customer terms in every case: detention $85/h after 2 free hours, customer pays lumper at cost.
Carrier terms in every case: detention $75/h after 2 free hours.
"""

from __future__ import annotations

import csv
import io
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from app import samples
from app.api import service
from app.store import Store


@dataclass
class Case:
    load_id: str
    what: str
    # the papers
    carrier_linehaul: float = 2100.0  # on the rate con
    tms_carrier_linehaul: float | None = None  # in the TMS csv; None = same as the rate con
    customer_linehaul: float = 2500.0
    lumper_cap: float = 250.0
    lumper: float | None = None  # receipt amount; None = no receipt
    detention_claim: float | None = None  # carrier's detention invoice; None = none sent
    pod: bool = True
    signed: bool = True
    pieces: tuple[int, int] = (20, 20)  # expected, received
    osd: str = "None"
    times: tuple[str, str] = ("09:00", "10:30")  # time in, time out at the receiver
    pod_date: str = "12/15/2026"
    tms_date: str = "2026-12-15"
    # the answer
    codes: set[str] = field(default_factory=set)
    status: str = "ready_to_bill"
    held: float = 0.0
    ready: float = 0.0


CASES = [
    Case("LD-2001", "Clean load, nothing extra",
         ready=2500.0),
    # customer 2500 linehaul + 180 lumper at cost; 180 is under the 250 cap
    Case("LD-2002", "Clean load with a lumper under the cap", lumper=180.0,
         ready=2680.0),
    # no POD: every line waits for it
    Case("LD-2003", "POD missing", pod=False,
         codes={"POD_MISSING"}, status="exceptions", held=2500.0),
    Case("LD-2004", "POD not signed", signed=False,
         codes={"POD_UNSIGNED"}, status="exceptions", held=2500.0),
    Case("LD-2005", "POD notes damage", osd="3 cartons crushed",
         codes={"OSD_NOTED"}, status="exceptions", held=2500.0),
    # no note, but 18 of 20 arrived: the rule must catch the count too
    Case("LD-2006", "Short delivery, no note written", pieces=(20, 18),
         codes={"OSD_NOTED"}, status="exceptions", held=2500.0),
    # rate con 2100 vs TMS 2000 holds only the linehaul line; the 180 lumper can still bill
    Case("LD-2007", "Linehaul on rate con differs from TMS", tms_carrier_linehaul=2000.0, lumper=180.0,
         codes={"LINEHAUL_MISMATCH"}, status="exceptions", held=2500.0, ready=180.0),
    # lumper 325 > cap 200 holds only the lumper line
    Case("LD-2008", "Lumper above the rate con cap", lumper_cap=200.0, lumper=325.0,
         codes={"LUMPER_OVER_CAP"}, status="exceptions", held=325.0, ready=2500.0),
    # 08:00 to 14:00 = 6 h, 4 h billable. Carrier may claim 4 × 75 = 300 but claims 350.
    # Customer is billed 4 × 85 = 340 for detention, and that line is held.
    Case("LD-2009", "Detention claimed above what the rate con allows", times=("08:00", "14:00"),
         detention_claim=350.0,
         codes={"DETENTION_OVERCLAIMED"}, status="exceptions", held=340.0, ready=2500.0),
    # a WARN, not a BLOCK: flagged, but nothing is held
    Case("LD-2010", "POD date one day off from TMS", pod_date="12/16/2026",
         codes={"DELIVERY_DATE_MISMATCH"}, ready=2500.0),
]


def _pdf(title: str, rows: list[tuple[str, str]]) -> bytes:
    pdf = samples._page(title)
    samples._rows(pdf, rows)
    return bytes(pdf.output())


def make_files(c: Case) -> dict[str, bytes]:
    files = {
        f"{c.load_id}_rate_confirmation.pdf": _pdf("RATE CONFIRMATION", [
            ("Broker:", samples.BROKER),
            ("Carrier:", "Eval Test Carriers LLC"),
            ("Load #:", c.load_id),
            ("Linehaul rate:", f"${c.carrier_linehaul:,.2f}"),
            ("Detention:", "$75.00/hr after 2 hrs free"),
            ("Lumper:", f"Reimbursed with receipt, max ${c.lumper_cap:,.2f}"),
            ("Dispatcher:", "Sam Test  (555) 010-0000  dispatch@evaltest.example"),
        ]),
    }
    if c.pod:
        files[f"{c.load_id}_pod.pdf"] = _pdf("BILL OF LADING / PROOF OF DELIVERY", [
            ("Load #:", c.load_id),
            ("Consignee:", "Eval Grocers DC"),
            ("Pieces:", f"{c.pieces[0]} cartons"),
            ("Delivered:", c.pod_date),
            ("Time in:", c.times[0]),
            ("Time out:", c.times[1]),
            ("Pieces received:", f"{c.pieces[1]}"),
            ("Exceptions (OS&D):", c.osd),
            ("Receiver signature:", "R. Test (signed)" if c.signed else "____________"),
        ])
    if c.lumper is not None:
        files[f"{c.load_id}_lumper_receipt.pdf"] = _pdf("LUMPER RECEIPT", [
            ("Facility:", "Eval Grocers DC"),
            ("Date:", c.pod_date),
            ("Reference / Load #:", c.load_id),
            ("Amount paid:", f"${c.lumper:,.2f}"),
        ])
    if c.detention_claim is not None:
        a, b = (int(t[:2]) + int(t[3:]) / 60 for t in c.times)
        files[f"{c.load_id}_detention_receipt.pdf"] = _pdf("DETENTION INVOICE", [
            ("From:", "Eval Test Carriers LLC"),
            ("To:", samples.BROKER),
            ("Load #:", c.load_id),
            ("Hours at receiver:", f"{b - a:g}"),
            ("Detention charge:", f"${c.detention_claim:,.2f}"),
        ])
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["load_id", "customer", "status", "delivery_date", "carrier_linehaul", "customer_linehaul",
                "customer_detention_free_hours", "customer_detention_rate_per_hour", "customer_pays_lumper"])
    w.writerow([c.load_id, "Eval Grocers Inc", "delivered", c.tms_date,
                c.tms_carrier_linehaul if c.tms_carrier_linehaul is not None else c.carrier_linehaul,
                c.customer_linehaul, 2.0, 85.0, "yes"])
    files[f"{c.load_id}_tms.csv"] = buf.getvalue().encode()
    return files


def run_case(store: Store, c: Case) -> dict:
    batch = service.ingest(store, make_files(c), actor="system:eval")
    state = store.loads.get(c.load_id)
    if state is None or state.result is None:
        return {"case": c, "codes": set(), "status": "not created", "held": 0.0, "ready": 0.0, "ok": False,
                "wrong": ["load not created"]}
    s = service.summary(state)
    got = {"codes": {e.code for e in state.result.exceptions}, "status": s["status"],
           "held": s["held_total"], "ready": s["ready_total"]}
    want = {"codes": c.codes, "status": c.status, "held": c.held, "ready": c.ready}
    wrong = [k for k in want if (abs(got[k] - want[k]) > 0.005 if k in ("held", "ready") else got[k] != want[k])]
    return {"case": c, **got, "ok": not wrong, "wrong": wrong, "files": batch["files"]}


def _codes(codes: set[str]) -> str:
    return ", ".join(sorted(codes)) or "none"


def report(results: list[dict], seconds: float) -> str:
    passed = sum(r["ok"] for r in results)
    lines = [
        f"# Whole-load run, {date.today().isoformat()} (measured)",
        "",
        "10 SYNTHETIC loads, one per kind of problem, sent through `service.ingest` (the same path as an upload).",
        "Extraction mode: rules (no AI calls, $0). Expected answers were worked out by hand from the rules.",
        "A load passes only if the problem codes, the status, the held dollars and the ready dollars all match.",
        "",
        "| # | load | case | expected problems | got | held (want / got) | ready (want / got) | pass |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(results, 1):
        c = r["case"]
        lines.append(f"| {i} | {c.load_id} | {c.what} | {_codes(c.codes)} | {_codes(r['codes'])} | "
                     f"${c.held:,.0f} / ${r['held']:,.0f} | ${c.ready:,.0f} / ${r['ready']:,.0f} | "
                     f"{'✅' if r['ok'] else '❌ ' + ', '.join(r['wrong'])} |")
    lines += ["", f"Score: **{passed} / {len(results)}** loads fully right. Time: {seconds:.1f} s for all 10.", "",
              "Caveat: clean, computer-made PDFs in one layout. This tests the rules and the wiring, not",
              "reading messy real documents (see SCAN_RUN_FREE.md and EXTRACT_RUN.md for that)."]
    return "\n".join(lines) + "\n"


def main() -> int:
    start = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp:
        store = Store(Path(tmp) / "eval.db")
        results = [run_case(store, c) for c in CASES]
    text = report(results, time.perf_counter() - start)
    out = Path(__file__).parent / "LOADS_RUN.md"
    out.write_text(text)
    print(text)
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
