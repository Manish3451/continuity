"""The Earshot call handoff (docs/EARSHOT_HANDOFF.md). No real network: Earshot is an httpx.MockTransport.

    TestClient ──▶ POST /api/tasks/{id}/earshot ──▶ earshot.create_job ──▶ MockTransport (fake Earshot)
    TestClient ──▶ POST /api/integrations/earshot/events ──▶ handle_event ──▶ apply_confirmation
"""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api import service
from app.integrations import earshot
from app.main import app
from app.store import Store, get_store, set_store

SECRET = "test-secret"
TASK = "LD-1042:DETENTION_OVERCLAIMED"
JOB = "J0123456789ab"
CONFIG = {"HANDOFF_SECRET": SECRET, "EARSHOT_URL": "http://earshot.test", "CONTINUITY_PUBLIC_URL": "http://cont.test"}


@pytest.fixture
def cfg(monkeypatch):
    values = dict(CONFIG)
    monkeypatch.setattr(earshot, "_cfg", lambda key: values.get(key, ""))
    return values


@pytest.fixture
def client(tmp_path, monkeypatch, cfg):
    set_store(Store(tmp_path / "test.db"))
    service.LIVE.clear()
    monkeypatch.setattr(earshot, "TRANSPORT", httpx.MockTransport(lambda r: httpx.Response(500)))
    with TestClient(app) as c:
        c.post("/api/demo/reset").raise_for_status()
        yield c


def fake_earshot(monkeypatch, seen: list):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        body = json.loads(request.content)
        return httpx.Response(200, json={"job_id": body["job_id"],
                                         "url": f"http://earshot.test/?job={body['job_id']}#live%20call"})
    monkeypatch.setattr(earshot, "TRANSPORT", httpx.MockTransport(handler))


def turns(*party: str) -> list[dict]:
    out = [{"speaker": "agent", "text": "Hi Chris, this is an automated billing assistant. Can you confirm $300?"}]
    for p in party:
        out += [{"speaker": "party", "text": p}, {"speaker": "agent", "text": "Thanks."}]
    return out


def event(kind: str, party: list[str], conf: dict | None = None, ended: bool = False) -> dict:
    body = {"job_id": JOB, "task_id": TASK, "load_id": "LD-1042", "event": kind,
            "call": {"mode": "earshot:text", "brain": "keyword", "voice": "us_female", "turns": turns(*party),
                     "started_at": "2026-12-19T17:02:11", "ended_at": "2026-12-19T17:04:00" if ended else None}}
    if conf:
        body["confirmation"] = conf
    return body


def post(client, body, secret=SECRET):
    headers = {"X-Handoff-Secret": secret} if secret is not None else {}
    return client.post("/api/integrations/earshot/events", json=body, headers=headers)


@pytest.fixture
def job(client):
    get_store().put_job(JOB, {"task_id": TASK, "load_id": "LD-1042"})
    return JOB


def det(client):
    load = client.get("/api/loads/LD-1042").json()
    exc = next(e for e in load["exceptions"] if e["code"] == "DETENTION_OVERCLAIMED")
    task = next(t for t in load["tasks"] if t["id"] == TASK)
    return load, exc, task


ACCEPT = {"type": "DETENTION_ACCEPTED", "value": {"amount": 300}, "quote": "Yeah, $300 is fine"}


# ---------- create a job ----------


def test_create_job_sends_contract_body_and_secret(client, monkeypatch):
    seen: list[httpx.Request] = []
    fake_earshot(monkeypatch, seen)
    r = client.post(f"/api/tasks/{TASK}/earshot")
    assert r.status_code == 200, r.text
    out = r.json()
    assert set(out) == {"job_id", "url", "ws_url"} and out["url"].startswith("http://earshot.test/?job=J")
    assert out["ws_url"] == "ws://earshot.test/ws/duplex"  # the in-app call opens this socket
    req = seen[0]
    assert str(req.url) == "http://earshot.test/api/handoff/jobs" and req.method == "POST"
    assert req.headers["X-Handoff-Secret"] == SECRET
    body = json.loads(req.content)
    assert set(body) == {"job_id", "task_id", "load_id", "exception_code", "broker", "contact", "ask", "facts",
                         "allowed", "opening", "callback_url"}
    assert body["job_id"] == out["job_id"] and len(body["job_id"]) == 13 and body["job_id"][0] == "J"
    int(body["job_id"][1:], 16)  # 12 hex chars
    assert body["task_id"] == TASK and body["load_id"] == "LD-1042"
    assert body["exception_code"] == "DETENTION_OVERCLAIMED"
    assert body["broker"] == "Sample Freight Brokerage LLC"
    assert set(body["contact"]) == {"name", "company", "phone", "email"}
    assert body["contact"]["name"] == "Chris Malone"
    assert body["facts"]["allowed"] == 300 and body["facts"]["claimed"] == 350
    assert "DETENTION_ACCEPTED" in body["allowed"] and "ESCALATE" in body["allowed"]
    assert body["opening"].startswith("Hi Chris, this is an automated billing assistant for Sample Freight")
    assert body["callback_url"] == "http://cont.test/api/integrations/earshot/events"
    assert get_store().get_job(out["job_id"])["task_id"] == TASK


def test_create_job_502_when_earshot_down(client, monkeypatch):
    def down(request):
        raise httpx.ConnectError("connection refused")
    monkeypatch.setattr(earshot, "TRANSPORT", httpx.MockTransport(down))
    r = client.post(f"/api/tasks/{TASK}/earshot")
    assert r.status_code == 502 and "not reachable" in r.json()["detail"]


def test_create_job_502_on_earshot_http_error(client):
    r = client.post(f"/api/tasks/{TASK}/earshot")  # the fixture's transport answers 500
    assert r.status_code == 502 and "500" in r.json()["detail"]


def test_create_job_503_when_not_configured(client, cfg):
    cfg["HANDOFF_SECRET"] = ""
    assert client.post(f"/api/tasks/{TASK}/earshot").status_code == 503


def test_create_job_404_unknown_task(client, monkeypatch):
    fake_earshot(monkeypatch, [])
    assert client.post("/api/tasks/LD-9999:NOPE/earshot").status_code == 404


def test_health_reachable_flag(client, monkeypatch):
    monkeypatch.setattr(earshot, "TRANSPORT", httpx.MockTransport(lambda r: httpx.Response(200, json={})))
    assert client.get("/api/health").json()["earshot"] is True

    def down(request):
        raise httpx.ConnectError("refused")
    monkeypatch.setattr(earshot, "TRANSPORT", httpx.MockTransport(down))
    assert client.get("/api/health").json()["earshot"] is False


# ---------- events ----------


def test_event_secret_checks(client, job, cfg):
    body = event("ended", [], ended=True)
    assert post(client, body, secret=None).status_code == 401
    assert post(client, body, secret="wrong").status_code == 401
    cfg["HANDOFF_SECRET"] = ""
    assert post(client, body).status_code == 503


def test_event_unknown_job_404(client):
    assert post(client, event("ended", [])).status_code == 404


def test_confirmation_resolves_detention(client, job):
    r = post(client, event("confirmation", ["Chris here.", "Yeah, $300 is fine, go ahead."], ACCEPT))
    assert r.status_code == 200 and r.json()["ok"] is True and r.json()["applied"] is True
    load, exc, task = det(client)
    assert exc["resolved"] is True and task["status"] == "resolved"
    call = next(c for c in load["calls"] if c["id"] == f"earshot-{JOB}")
    assert call["mode"].startswith("earshot:") and call["task_id"] == TASK
    assert call["turns"][1]["speaker"] == "party"
    c = call["confirmations"][0]
    assert c["type"] == "DETENTION_ACCEPTED" and c["by"] == "Chris Malone" and c["call_id"] == f"earshot-{JOB}"
    assert call["turns"][c["turn_index"]]["text"] == "Yeah, $300 is fine, go ahead."
    actors = {(a["actor"], a["action"]) for a in load["audit"]}
    assert ("carrier:Chris Malone", "confirmation") in actors and ("earshot", "call_started") in actors

    post(client, event("ended", ["Chris here.", "Yeah, $300 is fine, go ahead."], ended=True))
    load, _, task = det(client)
    call = next(c for c in load["calls"] if c["id"] == f"earshot-{JOB}")
    assert call["status"] == "ended" and call["ended_at"] and call["outcome"] == "DETENTION_ACCEPTED"
    assert task["status"] == "resolved"
    assert ("earshot", "call_ended") in {(a["actor"], a["action"]) for a in load["audit"]}


def test_invented_quote_rejected(client, job):
    r = post(client, event("confirmation", ["I need to check with the driver."], ACCEPT))
    assert r.json()["applied"] is False and "quote" in r.json()["reason"]
    load, exc, task = det(client)
    assert exc["resolved"] is False and task["confirmations"] == []
    assert any(a["action"] == "confirmation_rejected" for a in load["audit"])


def test_quote_in_agent_turn_does_not_count(client, job):
    conf = {"type": "DETENTION_ACCEPTED", "value": {"amount": 300}, "quote": "Can you confirm $300?"}
    assert post(client, event("confirmation", ["Hmm."], conf)).json()["applied"] is False


def test_type_not_allowed_rejected(client, job):
    conf = {"type": "POD_SENT", "value": {}, "quote": "I sent it"}
    r = post(client, event("confirmation", ["I sent it already."], conf))
    assert r.json()["applied"] is False and det(client)[1]["resolved"] is False


def test_duplicate_event_applied_once(client, job):
    body = event("confirmation", ["Yeah, $300 is fine."], ACCEPT)
    assert post(client, body).json()["applied"] is True
    second = post(client, body).json()
    assert second == {"ok": True, "applied": False, "reason": "duplicate"}
    load, _, task = det(client)
    assert len(task["confirmations"]) == 1
    assert sum(1 for a in load["audit"] if a["action"] == "confirmation") == 1
    assert sum(1 for c in load["calls"] if c["id"] == f"earshot-{JOB}") == 1


def test_ended_without_confirmation_sets_retry(client, job):
    post(client, event("confirmation", ["Who is this?"], None))  # transcript update only
    assert det(client)[2]["status"] == "calling"
    r = post(client, event("ended", ["Who is this?", "Bye."], ended=True))
    assert r.json() == {"ok": True}
    load, exc, task = det(client)
    assert task["status"] == "retry" and exc["resolved"] is False
    call = next(c for c in load["calls"] if c["id"] == f"earshot-{JOB}")
    assert call["status"] == "ended" and call["outcome"] is None and len(call["turns"]) == 5
