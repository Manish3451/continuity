"""PAID smoke test: 6 documents through Jev, the LLM, and the free keyword baseline.

    uv run python -m eval.scope_run

Cost: well under $0.01 (Jev ~ $0.00002, Haiku ~ $0.001). Capped by LLM_MAX_COST_USD.
Writes eval/SCOPE_RUN.md with the measured numbers.
"""

from __future__ import annotations

import tempfile
import time
from datetime import date
from pathlib import Path

from app.extraction.clients import ClientError, JevClient, LLMClient, meter
from app.extraction.parsers import parse_file
from app.extraction.scope import jev_scope, keyword_scope, llm_scope
from app.samples import write_files

EXPECTED = {
    "LD-1042_rate_confirmation.pdf": "rate_confirmation",
    "LD-1042_pod.pdf": "pod",
    "LD-1042_lumper_receipt.pdf": "lumper_receipt",
    "LD-1042_detention_receipt.pdf": "detention_receipt",
    "loads.csv": "load_csv",
    "team_lunch_menu.txt": "other",  # out of scope: should be dropped
}
MENU = b"""Friday team lunch - order by 11am
Margherita pizza ........ $12.00
Pepperoni pizza ......... $14.00
Garden salad ............ $8.50
Delivery to the office, 2nd floor. Ask for Sam at the front desk.
"""


def main() -> None:
    tmp = Path(tempfile.mkdtemp())
    files = {p.name: p.read_bytes() for p in write_files(tmp)}
    files["team_lunch_menu.txt"] = MENU
    jev, llm = JevClient(), LLMClient()
    rows = []
    for name, expected in EXPECTED.items():
        doc = parse_file(name, files[name])
        row = {"file": name, "expected": expected}
        for label, fn in (("jev", lambda d: jev_scope(d, jev)), ("llm", lambda d: llm_scope(d, llm)),
                          ("keyword", keyword_scope)):
            start = time.perf_counter()
            try:
                r = fn(doc)
                row[label] = (r.in_scope, r.doc_type, r.keep, (time.perf_counter() - start) * 1000, r.cost_usd)
            except ClientError as e:
                row[label] = ("error", str(e)[:80])
        rows.append(row)
        print(name, {k: v for k, v in row.items() if k not in ("file",)})

    def cell(v, expected):
        if v[0] == "error":
            return f"error: {v[1]}"
        ok = (v[1] == expected) and (v[2] == (expected != "other"))
        return f"{'✅' if ok else '❌'} {v[0]:.2f} · {v[1]} · {'keep' if v[2] else 'drop'}"

    def score(label):
        return sum(1 for r in rows if r[label][0] != "error" and r[label][1] == r["expected"]
                   and r[label][2] == (r["expected"] != "other"))

    def total(label, i):
        return sum(r[label][i] for r in rows if r[label][0] != "error")

    out = [f"# Scope run, {date.today()} (measured)", "",
           "6 documents: the 5 SYNTHETIC LD-1042 files + 1 out-of-scope text (a lunch menu).",
           "Cell = in-scope probability · predicted type · keep/drop (drop if < 0.15). "
           "✅ = right type AND right keep/drop.", "",
           "| file | expected | Jev | LLM (" + llm.model + ") | keyword baseline |", "|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r['file']} | {r['expected']} | {cell(r['jev'], r['expected'])} | "
                   f"{cell(r['llm'], r['expected'])} | {cell(r['keyword'], r['expected'])} |")
    out += ["", "| | Jev | LLM | keyword |", "|---|---|---|---|",
            f"| correct | {score('jev')}/6 | {score('llm')}/6 | {score('keyword')}/6 |",
            f"| total latency | {total('jev', 3):.0f} ms | {total('llm', 3):.0f} ms | {total('keyword', 3):.0f} ms |",
            f"| total cost | ${total('jev', 4):.6f} | ${total('llm', 4):.6f} | $0 |", "",
            f"Jev cost is computed from its reported input tokens at the $0.042/M list price. "
            f"LLM cost is what OpenRouter reported. Total spent this run: ${meter().spent_usd:.6f}.", "",
            "Caveat: 6 clean synthetic documents is a smoke test, not an eval. The real eval (E6) "
            "uses varied layouts, scans and tricky out-of-scope files."]
    Path(__file__).with_name("SCOPE_RUN.md").write_text("\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
