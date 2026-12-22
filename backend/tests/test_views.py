"""The Sprint A shapes (app/api/views.py) on the five demo loads. Free: no network, no LLM.

    LD-1042  damage noted on the POD (holds every line) + detention overclaimed
    LD-1043  POD missing                (holds every line)
    LD-1044  clean                      (everything ready, all 8 checks pass)
    LD-1045  lumper over the cap        (only the lumper line is held)
    LD-1046  POD not signed             (holds every line)
"""

import pytest
from fastapi.testclient import TestClient

from app.api import views
from app.demo import reset_demo
from app.main import app
from app.store import Store, set_store


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "test.db")
    set_store(s)
    reset_demo(s)
    return s


@pytest.fixture
def client(store):
    return TestClient(app)


def test_line_kind_and_code_kind():
    assert views.line_kind("Detention (2 h × $75.00/h)") == "detention"
    assert views.line_kind("Lumper (at cost, 2026-03-03)") == "lumper"
    assert views.line_kind("Linehaul (rate con)") == "linehaul"
    assert views.code_kind("LUMPER_OVER_CAP") == "lumper"
    assert views.code_kind("DETENTION_OVERCLAIMED") == "detention"
    assert views.code_kind("LINEHAUL_MISMATCH") == "linehaul"
    assert views.code_kind("POD_UNSIGNED") == "all"


def test_clean_load_is_all_ready(store):
    state = store.get("LD-1044")
    rows = views.line_items(state)
    assert rows and all(r["status"] == "ready" for r in rows)
    m = views.money(state)
    assert m["held_total"] == 0
    assert m["ready_total"] == state.result.customer_total
    assert all(c["status"] == "passed" for c in views.checks(state))
    assert len(views.checks(state)) == 8


def test_lumper_over_cap_holds_only_the_lumper(store):
    state = store.get("LD-1045")
    rows = {r["kind"]: r for r in views.line_items(state)}
    assert rows["lumper"]["status"] == "held"
    assert rows["lumper"]["held_by"] == ["LUMPER_OVER_CAP"]
    assert rows["linehaul"]["status"] == "ready"
    m = views.money(state)
    assert m["held_total"] == rows["lumper"]["customer"]["amount"]
    assert m["held_total"] + m["ready_total"] == state.result.customer_total
    held_checks = [c["name"] for c in views.checks(state) if c["status"] == "held"]
    assert held_checks == ["Lumper was agreed and has a receipt"]


def test_pod_problem_holds_every_line(store):
    state = store.get("LD-1046")
    assert all(r["status"] == "held" for r in views.line_items(state))
    assert views.money(state)["ready_total"] == 0


def test_margin_and_evidence_on_linehaul(store):
    rows = {r["kind"]: r for r in views.line_items(store.get("LD-1044"))}
    lh = rows["linehaul"]
    assert lh["margin"] == round(lh["customer"]["amount"] - lh["carrier"]["amount"], 2)
    ev = lh["evidence"]
    assert ev and ev[0]["field"] == "linehaul" and ev[0]["quote"]


def test_activity_is_plain_english_newest_first(store):
    acts = views.activity(store.get("LD-1042"))
    assert acts and all(a["text"] for a in acts)
    assert acts[0]["at"] >= acts[-1]["at"]
    assert not any("_" in a["text"].split(":")[0] for a in acts)  # no raw event names before a colon


def test_api_detail_has_new_fields(client):
    d = client.get("/api/loads/LD-1045").json()
    assert {"line_items", "checks", "activity"} <= d.keys()
    assert {"held_total", "ready_total"} <= d["summary"].keys()


def test_api_followups_lists_open_tasks_first(client):
    rows = client.get("/api/followups").json()
    assert rows
    statuses = [r["status"] for r in rows]
    open_flags = [s != "resolved" for s in statuses]
    assert open_flags == sorted(open_flags, reverse=True)  # every open task comes before every resolved one
    assert {"task_id", "load_id", "ask", "status", "contact", "amount"} <= rows[0].keys()


def test_api_document_text_points_fields_at_lines(client, store):
    state = store.get("LD-1044")
    rc = next(d for d in state.documents if d.doc_type == "rate_confirmation")
    t = client.get(f"/api/loads/LD-1044/documents/{rc.filename}/text").json()
    assert t["pages"] and t["pages"][0]["lines"]
    f = next(x for x in t["fields"] if x["name"] == "linehaul")
    page = next(p for p in t["pages"] if p["number"] == f["page"])
    line = next(ln for ln in page["lines"] if ln["number"] == f["line"])
    assert f["quote"] in line["text"]


def test_api_document_text_404(client):
    assert client.get("/api/loads/LD-1044/documents/nope.pdf/text").status_code == 404


def test_upload_reports_reader_and_field_count(client):
    import tempfile
    from pathlib import Path

    from app.samples import write_files

    with tempfile.TemporaryDirectory() as d:
        write_files(Path(d))
        files = [("files", (p.name, p.read_bytes())) for p in sorted(Path(d).iterdir())]
    out = client.post("/api/upload", files=files).json()
    kept = [f for f in out["files"] if f["in_scope"]]
    assert kept and all(f["parser"] and f["pages"] >= 1 for f in kept)
    assert any(f["fields"] > 0 for f in kept)
