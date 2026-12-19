"""Scan eval: LD-1042 as scans and photos (SYNTHETIC) → OCR → extraction → field accuracy.

    uv run python -m eval.scan_run --no-llm   # free: RapidOCR + label rules, writes eval/SCAN_RUN_FREE.md
    uv run python -m eval.scan_run            # PAID: + OCR → LLM extraction (needs key + your OK)

    write_scans()  ─▶ 4 files: image-only PDF, 2 JPEG scans, 1 tilted "phone photo" PNG
         │ parse_file (pypdf → rapidocr → vlm if poor and paid)
         │ extract (rules / rules+llm) + verify
         ▼
    fields right vs the answer key, OCR confidence, seconds per page, end-to-end rules check
"""

from __future__ import annotations

import sys
import tempfile
import time
from datetime import date
from pathlib import Path

from app.extraction import vlm
from app.extraction.clients import LLMClient, meter
from app.extraction.extract import SPECS, extract
from app.extraction.ocr import mean_confidence
from app.extraction.parsers import parse_file
from app.models import LoadBundle
from app.rules import reconcile
from app.samples import ld1042, write_scans
from eval.extract_run import DOCS, same, truth_for


def run(files: dict[str, bytes], mode: str, llm: LLMClient | None) -> dict:
    right = total = 0
    misses, flags, rows = [], [], []
    bundle = LoadBundle(load_id="LD-1042", record=ld1042().record)
    for doc_type, _ in DOCS:
        name = next(n for n in files if f"_{doc_type}." in n)
        start = time.perf_counter()
        doc = parse_file(name, files[name])
        seconds = time.perf_counter() - start
        ex = extract(doc, doc_type, mode=mode, client=llm)
        rec = ex.records[0].model_dump() if ex.records else {}
        want = truth_for(doc_type)
        got_right = 0
        for spec in SPECS[doc_type]:
            total += 1
            got = rec.get(spec.name) if rec else (ex.fields[spec.name].value if spec.name in ex.fields else None)
            if same(spec.name, got, want[spec.name]):
                right += 1
                got_right += 1
            else:
                misses.append(f"{doc_type}.{spec.name}")
        flags += [f"{doc_type}: {e}" for e in ex.errors if e.startswith(("verify:", "check:"))]
        conf = sum(mean_confidence(p) for p in doc.pages) / max(len(doc.pages), 1)
        rows.append({"file": name, "parser": doc.parser, "angle": doc.pages[0].angle if doc.pages else 0,
                     "conf": conf, "seconds": seconds, "pages": len(doc.pages),
                     "right": f"{got_right}/{len(SPECS[doc_type])}"})
        for r in ex.records:
            if doc_type == "rate_confirmation":
                bundle.rate_con = r
            elif doc_type == "pod":
                bundle.pod = r
            elif doc_type == "lumper_receipt":
                bundle.lumper.append(r)
            else:
                bundle.detention.append(r)
    result = reconcile(bundle)
    codes = sorted(e.code for e in result.exceptions)
    return {"mode": mode, "right": right, "total": total, "misses": misses, "flags": flags, "rows": rows,
            "codes": codes, "e2e": codes == ["DETENTION_OVERCLAIMED", "OSD_NOTED"]}


def main() -> None:
    paid = "--no-llm" not in sys.argv
    if not paid:
        vlm.running_tests = lambda: True  # free mode: the VLM gate stays shut, whatever keys exist
    files = {p.name: p.read_bytes() for p in write_scans(Path(tempfile.mkdtemp()))}
    llm = LLMClient() if paid else None
    results = [run(files, mode, llm) for mode in (["rules", "rules+llm"] if paid else ["rules"])]

    first = results[0]
    out = [f"# Scan extraction run, {date.today()} (measured)", "",
           "Load LD-1042 (SYNTHETIC) as 4 degraded files made by `samples.write_scans`: an image-only PDF "
           "(tilted 2°), two JPEG scans (-3°, 2.5°), a phone-photo PNG (-4°). OCR = RapidOCR, local, CPU. "
           "Document type is given.", "",
           "| file | parser | angle found | mean OCR conf | seconds | fields right (rules) |",
           "|---|---|---|---|---|---|"]
    for r in first["rows"]:
        out.append(f"| {r['file']} | {r['parser']} | {r['angle']:.1f}° | {r['conf']:.3f} "
                   f"| {r['seconds']:.2f} | {r['right']} |")
    out += ["", "| mode | fields right | end-to-end | missed fields |", "|---|---|---|---|"]
    for r in results:
        e2e = "✅" if r["e2e"] else "❌ " + ", ".join(r["codes"])
        out.append(f"| {r['mode']} | {r['right']}/{r['total']} | {e2e} | {', '.join(r['misses']) or '-'} |")
    out += ["", "Verify / check messages (rules mode):", ""]
    out += [f"- {f}" for f in first["flags"]] or ["- none"]
    secs = sum(r["seconds"] for r in first["rows"]) / sum(r["pages"] for r in first["rows"])
    out += ["", f"OCR speed: {secs:.2f} s per page on average (first file includes loading the models).",
            f"LLM: {llm.model if llm else 'not run (--no-llm)'}. Total spent: ${meter().spent_usd:.4f}.", "",
            "Caveat: synthetic scans of one clean layout. Real faxes, handwriting and stamps are harder."]
    Path(__file__).with_name("SCAN_RUN.md" if paid else "SCAN_RUN_FREE.md").write_text("\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
