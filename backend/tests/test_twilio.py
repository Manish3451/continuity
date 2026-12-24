"""The phone bridge (docs/PHONE.md) against a FAKE Twilio. No real calls, no paid brain.

    TestClient ──▶ POST /api/tasks/{id}/phone ──▶ place_call ──▶ httpx.MockTransport (fake Twilio REST)
    TestClient ──▶ POST /api/twilio/voice|gather|status/{call_id}  (signed like Twilio signs them)
                     └─▶ the free keyword brain, the same one the typed calls use
"""

import base64
import hashlib
import hmac
from urllib.parse import parse_qs

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api import service
from app.integrations import twilio_voice as tv
from app.main import app
from app.store import Store, get_store, set_store

TOKEN = "test-auth-token"
PUBLIC = "https://cont.test"
CONFIG = {"TWILIO_ACCOUNT_SID": "AC_test", "TWILIO_AUTH_TOKEN": TOKEN, "TWILIO_FROM_NUMBER": "+13125550000",
          "CONTINUITY_PUBLIC_URL": PUBLIC}
TASK = "LD-1042:DETENTION_OVERCLAIMED"
DIALABLE = "(312) 867-5309"  # a well-formed US number; the fake Twilio never dials anything


@pytest.fixture
def cfg(monkeypatch):
    values = dict(CONFIG)
    monkeypatch.setattr(tv, "_cfg", lambda key: values.get(key, ""))
    return values


@pytest.fixture
def seen(monkeypatch):
    """Requests the fake Twilio REST API received."""
    got: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        got.append(request)
        return httpx.Response(201, json={"sid": "CA0000000000000000000000000000test", "status": "queued"})
    monkeypatch.setattr(tv, "TRANSPORT", httpx.MockTransport(handler))
    return got


@pytest.fixture
def client(tmp_path, cfg, seen):
    set_store(Store(tmp_path / "test.db"))
    service.LIVE.clear()
    tv.PHONE.clear()
    with TestClient(app) as c:
        c.post("/api/demo/reset").raise_for_status()
        yield c


def set_phone(phone: str, task_id: str = TASK) -> None:
    store = get_store()
    state, task = store.find_task(task_id)
    task.contact.phone = phone
    store.save(state)


def sign(path: str, params: dict[str, str], token: str = TOKEN) -> str:
    """How Twilio signs a webhook, written out independently of the code under test."""
    data = PUBLIC + path + "".join(k + params[k] for k in sorted(params))
    return base64.b64encode(hmac.new(token.encode(), data.encode(), hashlib.sha1).digest()).decode()


def hook(client, kind: str, call_id: str, params: dict[str, str] | None = None, signature: str | None = "auto"):
    path = f"/api/twilio/{kind}/{call_id}"
    params = {"CallSid": "CA0000000000000000000000000000test", "AccountSid": "AC_test", **(params or {})}
    headers = {} if signature is None else {"X-Twilio-Signature": sign(path, params) if signature == "auto"
                                            else signature}
    return client.post(path, data=params, headers=headers)


def start(client, task_id: str = TASK) -> str:
    set_phone(DIALABLE, task_id)
    r = client.post(f"/api/tasks/{task_id}/phone", json={"brain": "keyword"})
    assert r.status_code == 200, r.text
    return r.json()["call"]["id"]


def task_of(client, task_id: str = TASK) -> dict:
    load = client.get(f"/api/loads/{task_id.split(':')[0]}").json()
    return next(t for t in load["tasks"] if t["id"] == task_id)


# ---------- config + numbers ----------


def test_not_configured_is_503(client, cfg, seen):
    cfg.pop("TWILIO_AUTH_TOKEN")
    set_phone(DIALABLE)
    r = client.post(f"/api/tasks/{TASK}/phone")
    assert r.status_code == 503 and "phone not configured" in r.json()["detail"]
    assert seen == []  # nothing was sent to Twilio
    assert client.get("/api/health").json()["phone_ready"] is False


def test_http_public_url_is_not_ready(cfg):
    cfg["CONTINUITY_PUBLIC_URL"] = "http://localhost:8010"
    assert tv.phone_ready() is False


def test_health_phone_ready(client, monkeypatch):
    from app.integrations import earshot

    monkeypatch.setattr(earshot, "reachable", lambda: False)
    assert client.get("/api/health").json()["phone_ready"] is True


@pytest.mark.parametrize("raw,want", [
    ("(312) 867-5309", "+13128675309"),
    ("312.867.5309", "+13128675309"),
    ("1-312-867-5309", "+13128675309"),
    ("+1 312 867 5309", "+13128675309"),
])
def test_e164(raw, want):
    assert tv.to_e164(raw) == want


@pytest.mark.parametrize("raw,why", [
    ("+44 20 7946 0958", "only US"),
    ("867-5309", "10-digit"),
    ("call me", "not a phone number"),
    ("(012) 867-5309", "not a valid"),
    ("", "no phone"),
    ("(555) 010-4477", "demo number"),  # the sample loads' dispatcher
    ("(312) 555-0142", "demo number"),  # the reserved fictional 555-01xx lines
])
def test_bad_numbers(raw, why):
    with pytest.raises(tv.BadNumber, match=why):
        tv.to_e164(raw)


def test_demo_number_refused_with_400(client, seen):
    r = client.post(f"/api/tasks/{TASK}/phone")  # the demo task still has "(555) 010-4477"
    assert r.status_code == 400 and "demo number, not dialable" in r.json()["detail"]
    assert seen == [] and service.LIVE == {}


def test_unknown_task_404(client):
    assert client.post("/api/tasks/LD-0000:POD_MISSING/phone").status_code == 404


# ---------- the REST call ----------


def test_place_call_sends_the_right_form(client, seen):
    call_id = start(client)
    (req,) = seen
    assert req.method == "POST"
    assert str(req.url) == "https://api.twilio.com/2010-04-01/Accounts/AC_test/Calls.json"
    assert req.headers["Authorization"] == "Basic " + base64.b64encode(f"AC_test:{TOKEN}".encode()).decode()
    form = parse_qs(req.content.decode())
    assert form["To"] == ["+13128675309"] and form["From"] == ["+13125550000"]
    assert form["Url"] == [f"{PUBLIC}/api/twilio/voice/{call_id}"]
    assert form["StatusCallback"] == [f"{PUBLIC}/api/twilio/status/{call_id}"]
    assert form["StatusCallbackEvent"] == ["answered", "completed"]
    assert form["Record"] == ["false"]
    assert task_of(client)["status"] == "calling"


def test_twilio_error_is_502_and_task_retries(client, monkeypatch):
    monkeypatch.setattr(tv, "TRANSPORT", httpx.MockTransport(
        lambda r: httpx.Response(400, json={"message": "The 'To' number is not a valid phone number."})))
    set_phone(DIALABLE)
    r = client.post(f"/api/tasks/{TASK}/phone", json={"brain": "keyword"})
    assert r.status_code == 502 and "not a valid phone number" in r.json()["detail"]
    assert service.LIVE == {} and tv.PHONE == {}
    assert task_of(client)["status"] == "retry"


# ---------- the signature ----------


def test_signature_matches_twilios_documented_example():
    params = {"CallSid": "CA1234567890ABCDE", "Caller": "+12349013030", "Digits": "1234",
              "From": "+12349013030", "To": "+18005551212"}
    got = tv.signature("12345", "https://mycompany.com/myapp.php?foo=1&bar=2", list(params.items()))
    assert got == "0/KCTR6DLpKmkAf8muzZqo1nDgQ="


def test_signature_ok_and_tampering():
    params = [("CallStatus", "completed"), ("CallSid", "CA1")]
    good = tv.signature(TOKEN, PUBLIC + "/x", params)
    assert tv.signature_ok(TOKEN, PUBLIC + "/x", params, good)
    assert not tv.signature_ok(TOKEN, PUBLIC + "/x", [("CallStatus", "busy"), ("CallSid", "CA1")], good)
    assert not tv.signature_ok(TOKEN, PUBLIC + "/y", params, good)
    assert not tv.signature_ok("other-token", PUBLIC + "/x", params, good)
    assert not tv.signature_ok(TOKEN, PUBLIC + "/x", params, None)


@pytest.mark.parametrize("kind", ["voice", "gather", "status"])
def test_webhooks_reject_bad_signature(client, kind):
    call_id = start(client)
    assert hook(client, kind, call_id, signature=None).status_code == 403
    assert hook(client, kind, call_id, signature="AAAAAAAAAAAAAAAAAAAAAAAAAAA=").status_code == 403
    wrong_token = sign(f"/api/twilio/{kind}/{call_id}", {"CallSid": "x"}, token="nope")
    assert hook(client, kind, call_id, signature=wrong_token).status_code == 403


# ---------- a whole fake call ----------


def test_full_phone_call_captures_exact_quote(client):
    call_id = start(client)
    voice = hook(client, "voice", call_id)
    assert voice.status_code == 200 and voice.headers["content-type"].startswith("application/xml")
    xml = voice.text
    assert "This is an automated assistant calling for" in xml and "This call is not recorded." in xml
    assert "Can you confirm $300?" in xml
    assert f'action="{PUBLIC}/api/twilio/gather/{call_id}"' in xml and 'input="speech"' in xml
    assert 'speechTimeout="auto"' in xml and 'language="en-US"' in xml

    said = "Okay fine, $300 works."
    gather = hook(client, "gather", call_id, {"SpeechResult": said, "Confidence": "0.93"})
    assert gather.status_code == 200
    assert gather.text.endswith("<Hangup/></Response>") and "$300 for detention" in gather.text

    load = client.get("/api/loads/LD-1042").json()
    call = next(c for c in load["calls"] if c["id"] == call_id)
    assert call["mode"] == "phone" and call["brain"] == "keyword" and call["status"] == "ended"
    assert call["turns"][0]["text"].startswith("This is an automated assistant")  # disclosure is on record
    (conf,) = call["confirmations"]
    assert conf["type"] == "DETENTION_ACCEPTED" and conf["value"]["amount"] == 300.0
    assert conf["quote"] in said and call["turns"][conf["turn_index"]]["text"] == said
    det = next(e for e in load["exceptions"] if e["code"] == "DETENTION_OVERCLAIMED")
    assert det["resolved"] is True

    # Twilio's final status callback after our <Hangup/> changes nothing.
    assert hook(client, "status", call_id, {"CallStatus": "completed"}).status_code == 204
    assert task_of(client)["status"] == "resolved"


def test_silence_reprompts_then_hangs_up(client):
    call_id = start(client)
    hook(client, "voice", call_id)
    first = hook(client, "gather", call_id, {"SpeechResult": ""})
    assert "didn't hear you" in first.text and "<Gather" in first.text
    second = hook(client, "gather", call_id)  # no SpeechResult at all
    assert "<Hangup/>" in second.text
    assert task_of(client)["status"] == "retry"


@pytest.mark.parametrize("status", ["no-answer", "busy", "failed"])
def test_status_not_answered_is_no_answer(client, status):
    call_id = start(client)
    assert hook(client, "status", call_id, {"CallStatus": status}).status_code == 204
    task = task_of(client)
    assert task["status"] == "retry" and task["attempts"] == 1
    call = next(c for c in client.get("/api/loads/LD-1042").json()["calls"] if c["id"] == call_id)
    assert call["outcome"] == "NO_ANSWER" and call["status"] == "ended"
    assert [t["speaker"] for t in call["turns"]] == ["system"]  # the unheard opening line is not on record
    assert call_id not in service.LIVE and call_id not in tv.PHONE


def test_hang_up_mid_call_ends_the_session(client):
    call_id = start(client)
    hook(client, "voice", call_id)
    assert hook(client, "status", call_id, {"CallStatus": "completed"}).status_code == 204
    assert task_of(client)["status"] == "retry" and task_of(client)["attempts"] == 0
    assert call_id not in service.LIVE


def test_unknown_call_gets_polite_hangup(client):
    r = hook(client, "voice", "call_gone")
    assert r.status_code == 200 and "<Hangup/>" in r.text


# ---------- TwiML ----------


def test_twiml_escapes_text(cfg):
    xml = tv.twiml_say_gather(['Tom & Jerry <Trucking> said "ok"'], "call_1")
    assert "Tom &amp; Jerry &lt;Trucking&gt;" in xml and "<Trucking>" not in xml
    assert tv.twiml_hangup(["a < b"]).count("<") == tv.twiml_hangup(["a b"]).count("<")


def test_disclosure_is_configurable(client, cfg):
    cfg["PHONE_DISCLOSURE"] = "Automated call from {broker} re {load_id}."
    call_id = start(client)
    assert "re LD-1042." in hook(client, "voice", call_id).text
    cfg["PHONE_DISCLOSURE"] = "off"
    _, task = get_store().find_task(TASK)
    assert tv.disclosure(task) == ""
