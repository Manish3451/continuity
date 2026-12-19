"""Run LD-1042 through the rules and print the result.

    uv run python -m app.cli            # print the result
    uv run python -m app.cli --files    # also write the 5 sample files to data/samples/
    uv run python -m app.cli --pipeline data/samples   # parse → scope → extract → reconcile real files (free)
"""

from __future__ import annotations

import sys
from pathlib import Path

from app.models import LoadResult
from app.rules import reconcile
from app.samples import ld1042, write_files


def show(result: LoadResult) -> None:
    print(f"\nLoad {result.load_id}: {result.status.upper()}\n")
    for e in result.exceptions:
        print(f"  [{e.severity.value.upper():5}] {e.code}")
        print(f"          {e.message}")
        if e.follow_up:
            print(f"          follow up -> {e.follow_up}")
    if not result.exceptions:
        print("  no exceptions")
    print("\n  Bill customer:")
    for line in result.customer_invoice:
        print(f"    {line.description:42} ${line.amount:>10,.2f}")
    print(f"    {'TOTAL':42} ${result.customer_total:>10,.2f}")
    print("\n  Pay carrier:")
    for line in result.carrier_pay:
        print(f"    {line.description:42} ${line.amount:>10,.2f}")
    print(f"    {'TOTAL':42} ${result.carrier_total:>10,.2f}")
    print(f"\n  Margin: ${result.margin:,.2f}\n")


def run_pipeline(folder: Path) -> None:
    from app.pipeline import process

    files = {p.name: p.read_bytes() for p in sorted(folder.iterdir()) if p.is_file()}
    batch = process(files, scope="keyword", mode="rules")
    for f in batch.files:
        kind = f.scope.doc_type if f.scope else "?"
        problems = (f.extraction.errors if f.extraction else []) + ([f.error] if f.error else [])
        print(f"  {f.filename:34} {kind:18} {'; '.join(problems) or 'ok'}")
    for name in batch.dropped:
        print(f"  dropped (out of scope): {name}")
    for name in batch.unassigned:
        print(f"  unassigned (no load id): {name}")
    for result in batch.loads:
        show(result)


if __name__ == "__main__":
    if "--pipeline" in sys.argv:
        run_pipeline(Path(sys.argv[sys.argv.index("--pipeline") + 1]))
        sys.exit()
    if "--files" in sys.argv:
        for p in write_files(Path("data/samples")):
            print("wrote", p)
    show(reconcile(ld1042()))
