"""Shared test setup: login and the inbox start switched OFF, whatever the real .env says.

    real .env (may have SUPABASE_JWT_SECRET, INBOX_SECRET) ──✗── tests
    auth._cfg / inbox_routes._cfg ──▶ {} (empty)   a test that needs a value patches it again
"""

import pytest


@pytest.fixture(autouse=True)
def _login_and_inbox_off(monkeypatch):
    from app import auth
    from app.api import inbox_routes

    monkeypatch.setattr(auth, "_cfg", lambda key: "")
    monkeypatch.setattr(inbox_routes, "_cfg", lambda key: "")
