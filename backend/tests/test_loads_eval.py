"""The whole-load eval runs in CI: if a rule or the wiring breaks, one of these 10 fails."""

import pytest

from app.store import Store
from eval.loads_run import CASES, run_case


@pytest.mark.parametrize("case", CASES, ids=[c.load_id for c in CASES])
def test_load_decided_right(case, tmp_path, monkeypatch):
    monkeypatch.setenv("EXTRACT_MODE", "rules")
    r = run_case(Store(tmp_path / "eval.db"), case)
    assert r["ok"], (f"{case.load_id} {case.what}: wrong {r['wrong']} "
                     f"(got {r['codes']}, held {r['held']}, ready {r['ready']})")
