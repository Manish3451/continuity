"""The HTTP API with FastAPI's TestClient. No network: the call agent is a tiny fake.

    TestClient ──▶ app.main ──▶ routes ──▶ service ──▶ Store (temporary SQLite file)
                                             └─ new_session / run_simulation  → FakeSession
"""

import pytest
from fastapi.testclient import TestClient

from app.api import service
from app.followup.models import CallRecord, CallTurn, Confirmation, ConfirmationType, TurnResult
from app.main import app
from app.samples import write_files
from app.store import Store, set_store


class FakeSession:
    """Accepts $300 when the party says '300'; otherwise asks again."""

    def __init__(self, task, load_summary, mode="text"):
        self.task = task
        self.record = CallRecord(id="call_fake", task_id=task.id, load_id=task.load_id, brain="keyword", mode=mode)

    def start(self) -> str:
        text = f"Hi, this is the billing assistant about {self.task.load_id}."
        self.record.turns.append(CallTurn(speaker="agent", text=text))
        return text

    def turn(self, text: str) -> TurnResult:
        self.record.turns.append(CallTurn(speaker="party", text=text))
        new = []
        if "300" in text:
            new.append(Confirmation(type=ConfirmationType.DETENTION_ACCEPTED, value={"amount": 300}, quote=text,
                                    turn_index=len(self.record.turns) - 1, call_id=self.record.id))
            self.record.confirmations += new
        done = bool(new)
        reply = "Thanks, goodbye." if done else "Can you confirm $300?"
        self.record.turns.append(CallTurn(speaker="agent", text=reply))
        if done:
            self.end()
        return TurnResult(agent_text=reply, done=done, confirmations=new)

    def end(self) -> CallRecord:
        self.record.status = "ended"
        self.record.outcome = self.record.confirmations[-1].type if self.record.confirmations else None
        return self.record


def fake_simulation(task, load_summary, persona, brain):
    s = FakeSession(task, load_summary, mode=f"simulated:{persona}")
    s.start()
    s.turn("Yeah, $300 is fine." if persona == "cooperative" else "I don't know")
    return s.end()


@pytest.fixture
def client(tmp_path, monkeypatch):
    set_store(Store(tmp_path / "test.db"))
    service.LIVE.clear()
    monkeypatch.setattr(service, "new_session", lambda task, summary, mode, brain: FakeSession(task, summary, mode))
    monkeypatch.setattr(service, "run_simulation", fake_simulation)
    monkeypatch.setattr(service, "personas", lambda: {"cooperative": "says yes", "disputes": "says no"})
    with TestClient(app) as c:
        c.post("/api/demo/reset").raise_for_status()
        yield c


def test_health_reports_booleans_only(client, monkeypatch):
    from app.integrations import earshot

    monkeypatch.setattr(earshot, "reachable", lambda: False)  # no real network
    h = client.get("/api/health").json()
    assert set(h) == {"llm", "jev", "vlm", "ocr", "brain", "earshot", "phone_ready", "auth_required"}
    assert all(isinstance(h[k], bool) for k in ("llm", "jev", "vlm", "ocr", "earshot", "phone_ready", "auth_required"))
    assert h["brain"] in ("llm", "keyword")


def test_demo_reset_loads_five_loads(client):
    out = client.post("/api/demo/reset").json()
    assert set(out) == {"loads", "dropped", "unassigned", "files"}
    by_id = {x["load_id"]: x for x in out["loads"]}
    assert set(by_id) == {"LD-1042", "LD-1043", "LD-1044", "LD-1045", "LD-1046"}
    assert by_id["LD-1044"]["status"] == "ready_to_bill" and by_id["LD-1044"]["at_risk"] == 0
    assert by_id["LD-1042"]["open_exceptions"] == 2


def test_list_loads(client):
    loads = client.get("/api/loads").json()
    assert len(loads) == 5
    keys = {"load_id", "customer", "carrier", "status", "open_exceptions", "open_tasks", "customer_total",
            "carrier_total", "margin", "at_risk", "held_total", "ready_total", "updated_at"}
    assert all(set(x) == keys for x in loads)


def test_detail_shape(client):
    d = client.get("/api/loads/LD-1042").json()
    assert set(d) == {"summary", "exceptions", "customer_invoice", "carrier_pay", "documents", "tasks", "calls",
                      "audit", "line_items", "checks", "activity"}
    exc = d["exceptions"][0]
    assert set(exc) == {"code", "severity", "message", "evidence", "follow_up", "resolved", "resolution", "task_id"}
    assert {e["code"] for e in d["exceptions"]} == {"OSD_NOTED", "DETENTION_OVERCLAIMED"}
    doc = next(x for x in d["documents"] if x["filename"] == "LD-1042_pod.pdf")
    assert set(doc) == {"filename", "doc_type", "parser", "in_scope", "classifier", "fields", "errors"}
    assert doc["fields"]["arrived_at"]["evidence"]["quote"].startswith("Time in")
    assert len(d["tasks"]) == 2
    assert client.get("/api/loads/NOPE").status_code == 404


def test_document_bytes(client):
    r = client.get("/api/loads/LD-1042/documents/LD-1042_pod.pdf")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert r.headers["content-type"] == "application/pdf"


def test_upload_pod_resolves_pod_missing(client, tmp_path):
    # LD-1043 has no POD. Upload one (LD-1042's POD, relabelled for LD-1043).
    assert "POD_MISSING" in [e["code"] for e in client.get("/api/loads/LD-1043").json()["exceptions"]]
    from fpdf import FPDF

    from app.samples import _page, _rows
    pdf: FPDF = _page("BILL OF LADING / PROOF OF DELIVERY")
    _rows(pdf, [("Load #:", "LD-1043"), ("Pieces:", "20 cartons"), ("Delivered:", "12/15/2026"),
                ("Time in:", "09:00"), ("Time out:", "10:00"), ("Pieces received:", "20"),
                ("Exceptions (OS&D):", "None"), ("Receiver signature:", "K. Park (signed)")])
    out = client.post("/api/upload", files=[("files", ("LD-1043_pod.pdf", bytes(pdf.output()), "application/pdf"))])
    assert out.status_code == 200
    summary = out.json()["loads"][0]
    assert summary["load_id"] == "LD-1043" and summary["status"] == "ready_to_bill"
    d = client.get("/api/loads/LD-1043").json()
    pod_missing = next(e for e in d["exceptions"] if e["code"] == "POD_MISSING")
    assert pod_missing["resolved"] is True
    assert d["tasks"][0]["status"] == "resolved"


def test_upload_new_files(client, tmp_path):
    paths = write_files(tmp_path / "f")
    files = [("files", (p.name, p.read_bytes(), "application/octet-stream")) for p in paths]
    out = client.post("/api/upload", files=files).json()
    assert [x["load_id"] for x in out["loads"]] == ["LD-1042"]
    assert len(client.get("/api/loads/LD-1042").json()["documents"]) == 5  # replaced, not duplicated


def test_manual_resolve(client):
    d = client.post("/api/loads/LD-1042/exceptions/OSD_NOTED/resolve",
                    json={"note": "Customer accepted the damage", "user": "maria"}).json()
    osd = next(e for e in d["exceptions"] if e["code"] == "OSD_NOTED")
    assert osd["resolved"] and "user:maria" in osd["resolution"]
    assert any(a["actor"] == "user:maria" for a in d["audit"])
    assert client.post("/api/loads/LD-1042/exceptions/NOPE/resolve", json={"note": "", "user": "x"}).status_code == 404


def test_packet_is_a_pdf(client):
    r = client.get("/api/loads/LD-1042/packet.pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")


def test_personas(client):
    assert {"id": "cooperative", "description": "says yes"} in client.get("/api/personas").json()


def test_call_flow_resolves_detention(client):
    started = client.post("/api/tasks/LD-1042:DETENTION_OVERCLAIMED/calls", json={"mode": "text"}).json()
    call_id = started["call"]["id"]
    assert "LD-1042" in started["agent_text"]
    t1 = client.post(f"/api/calls/{call_id}/turn", json={"text": "Who is this?"}).json()
    assert t1["done"] is False and t1["confirmations"] == []
    task = next(t for t in t1["load"]["tasks"] if t["exception_code"] == "DETENTION_OVERCLAIMED")
    assert task["status"] == "calling"
    t2 = client.post(f"/api/calls/{call_id}/turn", json={"text": "Yeah, $300 is fine."}).json()
    assert t2["done"] is True and t2["confirmations"][0]["type"] == "DETENTION_ACCEPTED"
    codes = {e["code"]: e for e in t2["load"]["exceptions"]}
    assert codes["DETENTION_OVERCLAIMED"]["resolved"] is True
    assert t2["load"]["summary"]["open_exceptions"] == 1
    ended = client.post(f"/api/calls/{call_id}/end").json()  # after the agent hung up: still fine
    assert ended["call"]["status"] == "ended"
    assert client.post("/api/calls/nope/turn", json={"text": "hi"}).status_code == 404


def test_call_end_without_outcome_retries(client):
    call_id = client.post("/api/tasks/LD-1042:OSD_NOTED/calls", json={"mode": "text"}).json()["call"]["id"]
    out = client.post(f"/api/calls/{call_id}/end").json()
    task = next(t for t in out["load"]["tasks"] if t["exception_code"] == "OSD_NOTED")
    assert task["status"] == "retry"


def test_simulate(client):
    out = client.post("/api/tasks/LD-1042:DETENTION_OVERCLAIMED/simulate", json={"persona": "cooperative"}).json()
    assert out["call"]["mode"] == "simulated:cooperative"
    det = next(e for e in out["load"]["exceptions"] if e["code"] == "DETENTION_OVERCLAIMED")
    assert det["resolved"] is True
    assert client.post("/api/tasks/LD-1042:OSD_NOTED/simulate", json={"persona": "nobody"}).status_code == 400
    assert client.post("/api/tasks/NOPE/simulate", json={"persona": "cooperative"}).status_code == 404


def test_store_survives_a_restart(client, tmp_path):
    client.post("/api/loads/LD-1042/exceptions/OSD_NOTED/resolve", json={"note": "ok", "user": "maria"})
    again = Store(tmp_path / "test.db")
    assert "OSD_NOTED" in again.get("LD-1042").resolutions
    assert again.get_file("LD-1042", "LD-1042_pod.pdf").startswith(b"%PDF")


def test_data_dir_env_override(tmp_path, monkeypatch):
    """CONTINUITY_DATA_DIR moves the database (a Render disk); without it, backend/data as before."""
    from app import config
    from app.store import db_path

    monkeypatch.delenv("CONTINUITY_DATA_DIR", raising=False)
    assert config.data_dir() == config.DEFAULT_DATA_DIR
    monkeypatch.setenv("CONTINUITY_DATA_DIR", str(tmp_path / "disk"))
    assert db_path() == tmp_path / "disk" / "continuity.db"
    assert Store().path == tmp_path / "disk" / "continuity.db"
    assert (tmp_path / "disk").is_dir()


# ---------- once against Builder B's REAL call agent (free keyword brain, scripted dispatchers) ----------


@pytest.fixture
def real_client(tmp_path):
    set_store(Store(tmp_path / "real.db"))
    service.LIVE.clear()
    with TestClient(app) as c:
        c.post("/api/demo/reset").raise_for_status()
        yield c


def test_real_personas_listed(real_client):
    ids = {p["id"] for p in real_client.get("/api/personas").json()}
    assert {"cooperative", "busy_callback", "disputes", "wrong_person", "no_answer"} <= ids


def test_real_simulate_cooperative_resolves_detention(real_client):
    out = real_client.post("/api/tasks/LD-1042:DETENTION_OVERCLAIMED/simulate",
                           json={"persona": "cooperative", "brain": "keyword"}).json()
    assert out["call"]["outcome"] == "DETENTION_ACCEPTED"
    det = next(e for e in out["load"]["exceptions"] if e["code"] == "DETENTION_OVERCLAIMED")
    assert det["resolved"] is True


def test_real_simulate_no_answer_retries(real_client):
    out = real_client.post("/api/tasks/LD-1046:POD_UNSIGNED/simulate",
                           json={"persona": "no_answer", "brain": "keyword"}).json()
    task = next(t for t in out["load"]["tasks"] if t["id"] == "LD-1046:POD_UNSIGNED")
    assert task["status"] == "retry" and task["attempts"] == 1  # system-turn NO_ANSWER accepted


def test_real_live_text_call(real_client):
    started = real_client.post("/api/tasks/LD-1046:POD_UNSIGNED/calls",
                               json={"mode": "text", "brain": "keyword"}).json()
    call_id = started["call"]["id"]
    assert "LD-1046" in started["agent_text"]
    turn = real_client.post(f"/api/calls/{call_id}/turn",
                            json={"text": "Yes, I'll email the signed POD by tomorrow"}).json()
    assert [c["type"] for c in turn["confirmations"]] == ["POD_WILL_SEND"]
    task = next(t for t in turn["load"]["tasks"] if t["id"] == "LD-1046:POD_UNSIGNED")
    assert task["status"] == "waiting_document"
    assert real_client.post(f"/api/calls/{call_id}/end").json()["call"]["status"] == "ended"
