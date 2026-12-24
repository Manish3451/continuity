"""Optional Supabase login: HS256 tokens made here with PyJWT, no real Supabase project.

    login off (no SUPABASE_JWT_SECRET) ──▶ everything open, as before
    login on  ──▶ /api/loads needs  Authorization: Bearer <jwt>
                  valid → 200   expired / wrong secret / wrong aud → 401   not invited → 403
                  /api/health, /api/inbox/*, /api/integrations/* stay open (own secrets)
"""

import time

import jwt
import pytest
from fastapi.testclient import TestClient

from app import auth
from app.api import service
from app.main import app
from app.store import Store, set_store

SECRET = "test-jwt-secret-at-least-32-bytes-long!!"
CFG = {"SUPABASE_JWT_SECRET": SECRET, "SUPABASE_URL": "https://example-project.supabase.co/",
       "SUPABASE_ANON_KEY": "public-anon-key", "ALLOWED_EMAILS": "Ops@Broker.example, boss@broker.example"}


def token(email="ops@broker.example", secret=SECRET, aud="authenticated", exp_in=3600) -> str:
    claims = {"sub": "user-1", "email": email, "aud": aud, "role": "authenticated",
              "exp": int(time.time()) + exp_in}
    return jwt.encode(claims, secret, algorithm="HS256")


def bearer(t: str) -> dict:
    return {"Authorization": f"Bearer {t}"}


@pytest.fixture
def client(tmp_path):
    set_store(Store(tmp_path / "test.db"))
    service.LIVE.clear()
    with TestClient(app) as c:
        yield c


@pytest.fixture
def login_on(monkeypatch):
    monkeypatch.setattr(auth, "_cfg", lambda key: CFG.get(key, ""))


def test_login_off_keeps_everything_open(client, monkeypatch):
    from app.integrations import earshot

    monkeypatch.setattr(earshot, "reachable", lambda: False)
    assert client.get("/api/loads").status_code == 200
    h = client.get("/api/health").json()
    assert h["auth_required"] is False and "supabase_url" not in h and "supabase_anon_key" not in h


def test_health_reports_public_supabase_config(client, login_on, monkeypatch):
    from app.integrations import earshot

    monkeypatch.setattr(earshot, "reachable", lambda: False)
    h = client.get("/api/health").json()  # no token needed
    assert h["auth_required"] is True
    assert h["supabase_url"] == "https://example-project.supabase.co"
    assert h["supabase_anon_key"] == "public-anon-key"
    assert SECRET not in str(h)


def test_valid_token_passes(client, login_on):
    assert client.get("/api/loads", headers=bearer(token())).status_code == 200
    assert client.get("/api/loads", headers=bearer(token(email="BOSS@broker.example"))).status_code == 200


@pytest.mark.parametrize("bad", [
    token(exp_in=-60),             # expired
    token(secret="wrong-secret-also-at-least-32-bytes!!"),  # signed by someone else
    token(aud="anon"),             # the public anon key's audience, not a signed-in user
    "not.a.jwt",
])
def test_bad_tokens_are_401(client, login_on, bad):
    r = client.get("/api/loads", headers=bearer(bad))
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"


def test_missing_token_is_401(client, login_on):
    assert client.get("/api/loads").status_code == 401
    assert client.post("/api/demo/reset").status_code == 401


def test_not_in_allowlist_is_403(client, login_on):
    r = client.get("/api/loads", headers=bearer(token(email="stranger@gmail.example")))
    assert r.status_code == 403 and r.json()["detail"] == "this account is not invited"


def test_no_allowlist_means_any_signed_in_user(client, monkeypatch):
    monkeypatch.setattr(auth, "_cfg", lambda key: SECRET if key == "SUPABASE_JWT_SECRET" else "")
    assert client.get("/api/loads", headers=bearer(token(email="anyone@x.example"))).status_code == 200


def test_query_token_only_for_get(client, login_on):
    assert client.get(f"/api/loads?access_token={token()}").status_code == 200
    assert client.post(f"/api/demo/reset?access_token={token()}").status_code == 401


def test_inbox_and_integrations_skip_login(client, login_on):
    # They answer with their own secret checks (503: not configured), not the login's 401.
    assert client.post("/api/inbox/webhook", json={"from": "a@b.c"}).status_code == 503
    r = client.post("/api/integrations/earshot/events", json={})
    assert r.json().get("detail") != "sign in required"


def test_email_and_phone_routes_need_login_but_twilio_webhooks_do_not(client, login_on):
    assert client.get("/api/tasks/T-1/email").status_code == 401
    assert client.post("/api/tasks/T-1/phone").status_code == 401
    # Twilio calls these itself: login is skipped, and its own signature check answers instead (403, not 401)
    assert client.post("/api/twilio/voice/C-1").status_code != 401
