"""Harder papers: the 10 B1 loads (SYNTHETIC) as scans, rough phone photos and an unseen wording.

    uv run python -m eval.loads_hard_run         # free: local OCR + label rules, writes eval/LOADS_HARD_RUN_FREE.md
    uv run python -m eval.loads_hard_run --llm   # PAID: layout B with rules+llm, hard cap $0.10, writes ..._LLM.md

    the same 10 cases and hand-worked answers as eval/loads_run.py
         │
         ├─ clean     the B1 PDFs                                  (reference)
         ├─ scan      office scan: grey paper, 2–4° tilt, dust, JPEG / image-only PDF
         ├─ rough     bad phone photo: 6–7° tilt, more blur, low-quality JPEG, dark table edge
         └─ layout B  same facts, different words: sentences, 12-hour times, "Hauler:" not "Carrier:"
         │
         ▼  service.ingest (real path: parse → OCR if needed → scope → extract → rules)
    a load passes only if problem codes, status, held $ and ready $ all match

No AI calls here. The paid version (LLM reads layout B) is a separate run that needs a key and an OK.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

from PIL import ImageOps

from app import samples
from app.store import Store
from eval.loads_run import CASES, Case, _pdf, make_files, run_case

# per document kind: how the file is saved, tilt, blur, JPEG quality
SCAN = {
    "rate_confirmation": ("pdf", 2.0, 0.6, None),
    "pod": ("jpg", -3.0, 0.6, 60),
    "lumper_receipt": ("jpg", 2.5, 0.9, 50),
    "detention_receipt": ("png", -4.0, 0.6, None),
}
ROUGH = {
    "rate_confirmation": ("jpg", -6.0, 1.2, 35),
    "pod": ("jpg", 7.0, 1.3, 30),
    "lumper_receipt": ("jpg", -6.5, 1.4, 30),
    "detention_receipt": ("png", 6.0, 1.2, None),
}


def _kind(filename: str) -> str | None:
    return next((k for k in SCAN if f"_{k}." in filename), None)


def degrade_files(files: dict[str, bytes], settings: dict, seed: int, tmp: Path) -> dict[str, bytes]:
    """Turn every PDF into a scan or photo. The TMS csv is a computer file, so it stays as it is."""
    out = {}
    for i, (name, data) in enumerate(files.items()):
        kind = _kind(name)
        if kind is None or not name.endswith(".pdf"):
            out[name] = data
            continue
        fmt, angle, blur, quality = settings[kind]
        src = tmp / name
        src.write_bytes(data)
        img = samples._degrade(samples._render_page(src), angle=angle, seed=seed * 10 + i, blur=blur,
                               background=225 if fmt == "png" else 205)
        if fmt == "png":
            img = ImageOps.expand(img, border=60, fill=70)  # the table the paper was lying on
        dst = tmp / f"{name.rsplit('.', 1)[0]}_scan.{fmt}"
        if fmt == "pdf":
            img.save(dst, "PDF", resolution=samples.SCAN_DPI)  # image-only PDF, no text layer
        elif fmt == "jpg":
            img.save(dst, "JPEG", quality=quality)
        else:
            img.save(dst, "PNG")
        out[f"{name.rsplit('.', 1)[0]}.{fmt}"] = dst.read_bytes()
    return out


def _clock(t: str) -> str:
    h, m = int(t[:2]), t[3:]
    return f"{(h - 1) % 12 + 1}:{m} {'AM' if h < 12 else 'PM'}"


def make_files_b(c: Case) -> dict[str, bytes]:
    """Layout B: the same facts as make_files, written the way another company might write them."""
    files = make_files(c)  # keeps the TMS csv and the file names
    m, d, y = c.pod_date.split("/")
    files[f"{c.load_id}_rate_confirmation.pdf"] = _pdf("Carrier Load Tender & Confirmation", [
        ("Ref:", f"{c.load_id}    Issued by {samples.BROKER}"),
        ("Hauler:", "Eval Test Carriers LLC"),
        ("", f"Total carrier pay (all-in freight): USD {c.carrier_linehaul:,.2f}"),
        ("", "Waiting time is paid at $75.00 per hour once the first 2 hours have passed."),
        ("", f"Unloading (lumper) fees are paid back up to ${c.lumper_cap:,.2f} when a receipt is provided."),
        ("", "Dispatch contact: Sam Test, 555-010-0000, dispatch@evaltest.example"),
    ])
    if c.pod:
        files[f"{c.load_id}_pod.pdf"] = _pdf("Delivery Receipt", [
            ("", f"Shipment ref {c.load_id}"),
            ("", "Ship to: Eval Grocers DC"),
            ("", f"Date: {m}/{d}/{y[2:]}"),
            ("", f"Arrival {_clock(c.times[0])}   Departure {_clock(c.times[1])}"),
            ("", f"Qty shipped {c.pieces[0]} ctns / Qty received {c.pieces[1]} ctns"),
            ("", f"Remarks: {'none' if c.osd == 'None' else c.osd}"),
            ("", "Signed by receiver: R. Test" if c.signed else "Signed by receiver:"),
        ])
    if c.lumper is not None:
        files[f"{c.load_id}_lumper_receipt.pdf"] = _pdf("Eval Grocers DC - Unloading Services", [
            ("", f"PO / load: {c.load_id}"),
            ("", f"Service date {y}-{m}-{d}"),
            ("", f"TOTAL DUE PAID: {c.lumper:,.2f} (card)"),
        ])
    if c.detention_claim is not None:
        a, b = (int(t[:2]) + int(t[3:]) / 60 for t in c.times)
        files[f"{c.load_id}_detention_receipt.pdf"] = _pdf("Invoice - Accessorial Charges", [
            ("", f"Your reference {c.load_id}"),
            ("", f"Driver waited {b - a:g} hours at consignee"),
            ("", f"Accessorial: detention ... ${c.detention_claim:,.2f}"),
        ])
    return files


def run_variant(name: str, tmp: Path) -> tuple[list[dict], float]:
    store = Store(tmp / f"{name}.db")
    work = tmp / name
    work.mkdir()
    results = []
    start = time.perf_counter()
    for n, c in enumerate(CASES):
        if name == "clean":
            files = make_files(c)
        elif name == "scan":
            files = degrade_files(make_files(c), SCAN, n, work)
        elif name == "rough":
            files = degrade_files(make_files(c), ROUGH, n, work)
        else:
            files = make_files_b(c)
        results.append(_run(store, c, files))
    return results, time.perf_counter() - start


def _run(store: Store, c: Case, files: dict[str, bytes]) -> dict:
    import eval.loads_run as base

    real = base.make_files
    base.make_files = lambda _c: files  # run_case builds the files itself; hand it ours
    try:
        return run_case(store, c)
    finally:
        base.make_files = real


def _cell(r: dict) -> str:
    if r["ok"]:
        return "✅"
    got = ", ".join(sorted(r["codes"])) or "no problems"
    return f"❌ got {got}, held ${r['held']:,.0f}"


VARIANTS = ["clean", "scan", "rough", "layout_b"]


def report(runs: dict[str, tuple[list[dict], float]]) -> str:
    lines = [
        f"# Harder papers run, {date.today().isoformat()} (measured)",
        "",
        "The 10 SYNTHETIC loads from LOADS_RUN.md, four ways. Extraction: local OCR (RapidOCR) + label rules.",
        "No AI calls, $0. A cell passes only if problem codes, status, held $ and ready $ all match the",
        "hand-worked answer.",
        "",
        "| # | case | " + " | ".join(VARIANTS) + " |",
        "|---|---|" + "---|" * len(VARIANTS),
    ]
    for i, c in enumerate(CASES):
        cells = [_cell(runs[v][0][i]) for v in VARIANTS]
        lines.append(f"| {i + 1} | {c.what} | " + " | ".join(cells) + " |")
    lines.append("| | **score** | " + " | ".join(
        f"**{sum(r['ok'] for r in runs[v][0])} / {len(CASES)}**" for v in VARIANTS) + " |")
    lines.append("| | seconds | " + " | ".join(f"{runs[v][1]:.1f}" for v in VARIANTS) + " |")
    lines += ["", "What each column is:", "",
              "- clean: the B1 PDFs with a text layer.",
              "- scan: office-scanner quality. Rate con as an image-only PDF, POD and lumper as JPEG, "
              "detention as a PNG photo; 2–4° tilt, grey paper, dust.",
              "- rough: a bad phone photo. 6–7° tilt, stronger blur, JPEG quality 30–35.",
              "- layout_b: clean PDFs, but the same facts in different words (sentences, 12-hour times, "
              "other labels). The label rules were not written for it.",
              ""]
    return "\n".join(lines) + "\n"


def main() -> int:
    paid = "--llm" in sys.argv
    if paid:  # must be set before the first config read
        os.environ["EXTRACT_MODE"] = "rules+llm"
        os.environ["LLM_MAX_COST_USD"] = "0.10"
    variants = ["layout_b"] if paid else VARIANTS
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        runs = {}
        for v in variants:
            runs[v] = run_variant(v, tmp)
            print(v, sum(r["ok"] for r in runs[v][0]), "/", len(CASES), f"{runs[v][1]:.1f}s", flush=True)
    if paid:
        from app import config
        from app.extraction.clients import meter

        text = report_llm(runs["layout_b"], config.get("LLM_MODEL"), meter().spent_usd)
        name = "LOADS_HARD_RUN_LLM.md"
    else:
        text = report(runs)
        name = "LOADS_HARD_RUN_FREE.md"
    (Path(__file__).parent / name).write_text(text)
    print(text)
    return 0


def report_llm(run: tuple[list[dict], float], model: str, spent: float) -> str:
    results, seconds = run
    lines = [
        f"# Harder papers run with the LLM, {date.today().isoformat()} (measured, PAID)",
        "",
        "Layout B only: the 10 SYNTHETIC loads, same facts, different wording. Extraction: rules+llm",
        "(the rules read what they can, the LLM fills the gaps, every value is checked against a quote).",
        f"Model: {model}.",
        "",
        "| # | case | layout_b, rules+llm |",
        "|---|---|---|",
    ]
    lines += [f"| {i + 1} | {c.what} | {_cell(r)} |" for i, (c, r) in enumerate(zip(CASES, results, strict=True))]
    lines += ["", f"Score: **{sum(r['ok'] for r in results)} / {len(CASES)}**. Time: {seconds:.1f} s. "
                  f"Spent: ${spent:.4f} (cap $0.10).", ""]
    if not all(r["ok"] for r in results):
        lines += ["What happened to each paper in the failed loads (classifier, type it was given, errors):", ""]
    for r in results:
        if r["ok"]:
            continue
        for f in r.get("files", []):
            if f["filename"].endswith(".csv"):
                continue
            errs = "; ".join(f["errors"]) or "no errors"
            lines.append(f"- {f['filename']}: {f['classifier']} said {f['doc_type']}"
                         f"{'' if f['in_scope'] else ' (DROPPED)'}, {f['fields']} fields. {errs}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
