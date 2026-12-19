"""Extraction eval on LD-1042 in two layouts (both SYNTHETIC).

    uv run python -m eval.extract_run --no-llm    # free: label rules only
    uv run python -m eval.extract_run             # PAID: + LLM and rules+LLM (~$0.01 with Haiku)

Layout A = the layout the label rules were written for. Layout B = same facts, different
wording. The document type is given (scope is tested separately), so this measures extraction only.
Writes eval/EXTRACT_RUN.md.
"""

from __future__ import annotations

import sys
import tempfile
from datetime import date
from pathlib import Path

from app.extraction.clients import LLMClient, meter
from app.extraction.extract import SPECS, extract
from app.extraction.parsers import parse_file
from app.models import LoadBundle
from app.rules import reconcile
from app.samples import ld1042, write_files, write_files_b

DOCS = [("rate_confirmation", "rate_con"), ("pod", "pod"), ("lumper_receipt", "lumper"),
        ("detention_receipt", "detention")]


def truth_for(doc_type: str) -> dict:
    t = ld1042()
    obj = {"rate_confirmation": t.rate_con, "pod": t.pod, "lumper_receipt": t.lumper[0],
           "detention_receipt": t.detention[0]}[doc_type]
    return obj.model_dump()


def same(name: str, got, want) -> bool:
    if name == "osd_notes":  # free text: what matters is "was a problem noted?"
        return bool(got) == bool(want)
    if name == "facility":
        return got is not None and str(want).split(",")[0].lower() in str(got).lower()
    if isinstance(want, float):
        return got is not None and abs(float(got) - want) < 0.01
    return got == want


def run(layout: str, files: dict[str, bytes], mode: str, llm: LLMClient | None) -> dict:
    right = total = 0
    misses: list[str] = []
    cost = 0.0
    bundle = LoadBundle(load_id="LD-1042", record=ld1042().record)  # CSV is read deterministically
    for doc_type, _ in DOCS:
        name = next(n for n in files if n.endswith(f"{doc_type}.pdf"))
        ex = extract(parse_file(name, files[name]), doc_type, mode=mode, client=llm)
        cost += ex.cost_usd
        rec = ex.records[0].model_dump() if ex.records else {}
        want = truth_for(doc_type)
        for spec in SPECS[doc_type]:
            total += 1
            got = rec.get(spec.name) if rec else (ex.fields[spec.name].value if spec.name in ex.fields else None)
            if same(spec.name, got, want[spec.name]):
                right += 1
            else:
                misses.append(f"{doc_type}.{spec.name}")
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
    ok = codes == ["DETENTION_OVERCLAIMED", "OSD_NOTED"] and result.customer_total == 3370 \
        and result.carrier_total == 2880
    return {"layout": layout, "mode": mode, "right": right, "total": total, "misses": misses,
            "codes": codes, "e2e": ok, "cost": cost}


def main() -> None:
    paid = "--no-llm" not in sys.argv
    tmp = Path(tempfile.mkdtemp())
    layouts = {"A (rules written for it)": {p.name: p.read_bytes() for p in write_files(tmp / "a")},
               "B (unseen wording)": {p.name: p.read_bytes() for p in write_files_b(tmp / "b")}}
    llm = LLMClient() if paid else None
    modes = ["rules", "llm", "rules+llm"] if paid else ["rules"]
    rows = [run(lay, files, mode, llm) for lay, files in layouts.items() for mode in modes]

    out = [f"# Extraction run, {date.today()} (measured)", "",
           f"Load LD-1042 (SYNTHETIC), 4 PDFs, {rows[0]['total']} fields. The document type is given. "
           "End-to-end ✅ = the rules then find exactly DETENTION_OVERCLAIMED + OSD_NOTED with the right totals.",
           "", "| layout | mode | fields right | end-to-end | cost | missed fields |", "|---|---|---|---|---|---|"]
    for r in rows:
        e2e = "✅" if r["e2e"] else "❌ " + ", ".join(r["codes"])
        out.append(f"| {r['layout']} | {r['mode']} | {r['right']}/{r['total']} | {e2e} "
                   f"| ${r['cost']:.4f} | {', '.join(r['misses']) or '-'} |")
    out += ["", f"LLM: {llm.model if llm else 'not run (--no-llm)'}. Total spent: ${meter().spent_usd:.4f}.", "",
            "Caveat: one load in two clean digital layouts. Scans, photos and real broker documents come in E5/E6."]
    Path(__file__).with_name("EXTRACT_RUN.md" if paid else "EXTRACT_RUN_FREE.md").write_text("\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
