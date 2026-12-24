"""Email drafts (Sprint C1): templates on the synthetic demo loads, the mailto link, and the two routes.

    reset_demo(temp Store) ──▶ every task ──▶ build_draft() ──▶ to, subject, numbers, quotes
    TestClient ──▶ GET /api/tasks/{id}/email   POST /api/tasks/{id}/email/sent ──▶ audit log + status
"""

from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from fastapi.testclient import TestClient

from app.demo import reset_demo
from app.followup.email import build_draft, mailto_url
from app.followup.models import FollowUpTask, TaskStatus
from app.main import app
from app.store import Store, set_store


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "email.db")
    reset_demo(s)
    return s


def draft(store: Store, task_id: str):
    state, task = store.find_task(task_id)
    return build_draft(task, state)


def test_every_demo_task_gets_a_draft(store):
    tasks = [(s, t) for s in store.all() for t in s.tasks]
    assert len(tasks) == 5  # LD-1042 x2, LD-1043, LD-1045, LD-1046 (LD-1044 is clean)
    for state, task in tasks:
        d = build_draft(task, state)
        assert d.to and "@" in d.to
        assert d.subject.startswith(f"{task.load_id}: ")
        assert d.body.startswith("Hi ")
        assert "[Your name]" in d.body
        assert "To settle it" in d.body
        assert d.mailto.startswith(f"mailto:{d.to}?")


def test_detention_overclaimed_numbers(store):
    d = draft(store, "LD-1042:DETENTION_OVERCLAIMED")
    assert d.to == "dispatch@prairieline.example"
    assert d.body.startswith("Hi Chris,")
    assert ("Your detention invoice claims $350.00. The rate con allows $300.00 "
            "(6 h at receiver - 2 h free = 4 h x $75.00/h).") in d.body
    assert '"Detention charge: $350.00"' in d.body  # the document's own words
    assert '"Time in: 08:00"' in d.body and '"Time out: 14:00"' in d.body
    assert 'Reply "We accept $300.00 detention for LD-1042."' in d.body


def test_pod_missing(store):
    d = draft(store, "LD-1043:POD_MISSING")
    assert d.subject == "LD-1043: signed POD needed"
    assert d.to == "ops@bluebonnet.example"
    assert "Hi Dana," in d.body and "signed POD attached" in d.body


def test_pod_unsigned_quotes_the_blank_signature(store):
    d = draft(store, "LD-1046:POD_UNSIGNED")
    assert d.subject == "LD-1046: signed POD needed"
    assert "no receiver signature" in d.body
    assert '"Receiver signature: ____________"' in d.body


def test_lumper_over_cap(store):
    d = draft(store, "LD-1045:LUMPER_OVER_CAP")
    assert "Your lumper receipt is $325.00. The rate con caps lumper at $200.00." in d.body
    assert '"Amount paid: $325.00"' in d.body
    assert '"Lumper: Reimbursed with receipt, max $200.00"' in d.body


def test_osd(store):
    d = draft(store, "LD-1042:OSD_NOTED")
    assert d.subject == "LD-1042: damage noted on the POD"
    assert "2 cartons damaged" in d.body and "photos" in d.body


def test_templates_without_demo_tasks(store):
    """LINEHAUL_MISMATCH and RATE_CON_MISSING have no call task in the demo; their templates still work."""
    state = store.get("LD-1044")
    base = {"load_id": "LD-1044", "carrier": "Summit Ridge Transport LLC"}
    line = FollowUpTask(id="LD-1044:LINEHAUL_MISMATCH", load_id="LD-1044", exception_code="LINEHAUL_MISMATCH",
                        ask="x", facts={**base, "rate_con": 2100.0, "tms": 2000.0})
    d = build_draft(line, state)
    assert "The rate con says $2,100.00. Our load record says $2,000.00." in d.body
    assert '"Linehaul rate: $2,100.00"' in d.body
    assert d.to == ""  # no contact on a hand-made task: the person fills it in
    assert d.body.startswith("Hello,")
    rc = FollowUpTask(id="t", load_id="LD-1044", exception_code="RATE_CON_MISSING", ask="x", facts=base)
    assert build_draft(rc, state).subject == "LD-1044: signed rate con needed"
    other = FollowUpTask(id="t2", load_id="LD-1044", exception_code="SOMETHING_NEW", ask="Ask for the BOL.", facts=base)
    assert "Ask for the BOL." in build_draft(other, state).body
    # a template whose numbers are missing falls back to the generic email, never a crash
    broken = FollowUpTask(id="t3", load_id="LD-1044", exception_code="DETENTION_OVERCLAIMED", ask="Ask.", facts=base)
    assert build_draft(broken, state).subject == "LD-1044: follow-up needed"


def test_mailto_is_encoded():
    url = mailto_url("ops@x.example", "LD-1: a & b?", "Line one\nTotal $5 & 50% = ok")
    head, _, query = url.partition("?")
    assert head == "mailto:ops@x.example"
    assert " " not in url and "\n" not in url
    assert "%0D%0A" in query and "%26" in query and "%25" in query
    parts = urlsplit(url)
    q = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert q["subject"] == "LD-1: a & b?"
    assert unquote(query.split("body=")[1]) == "Line one\r\nTotal $5 & 50% = ok"


@pytest.fixture
def client(tmp_path):
    set_store(Store(tmp_path / "api.db"))
    with TestClient(app) as c:
        c.post("/api/demo/reset").raise_for_status()
        yield c


def test_email_route(client):
    r = client.get("/api/tasks/LD-1043:POD_MISSING/email")
    assert r.status_code == 200
    d = r.json()
    assert set(d) == {"to", "subject", "body", "mailto"}
    assert d["subject"] == "LD-1043: signed POD needed"


def test_unknown_task_is_404(client):
    assert client.get("/api/tasks/NOPE:POD_MISSING/email").status_code == 404
    assert client.post("/api/tasks/NOPE:POD_MISSING/email/sent").status_code == 404


def test_mark_sent_logs_and_waits(client):
    r = client.post("/api/tasks/LD-1043:POD_MISSING/email/sent", json={"subject": "edited subject"})
    assert r.status_code == 200
    out = r.json()
    assert out["task"]["status"] == TaskStatus.WAITING_DOCUMENT
    event = out["load"]["audit"][-1]
    assert event["action"] == "email_marked_sent" and event["actor"] == "user:you"
    assert event["detail"]["subject"] == "edited subject"
    assert event["detail"]["to"] == "ops@bluebonnet.example"
    assert event["detail"]["status_before"] == "open"
    task = next(t for t in out["load"]["tasks"] if t["id"] == "LD-1043:POD_MISSING")
    assert task["status"] == "waiting_document"
    # saved: a fresh read of the load shows the same
    assert client.get("/api/loads/LD-1043").json()["audit"][-1]["action"] == "email_marked_sent"
    # no body at all also works
    assert client.post("/api/tasks/LD-1046:POD_UNSIGNED/email/sent").status_code == 200
