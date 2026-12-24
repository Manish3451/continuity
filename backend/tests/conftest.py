"""Shared test setup: every test runs as CI does, whatever the real .env says.

    real .env (may hold LLM_API_KEY, SUPABASE_JWT_SECRET, INBOX_SECRET...) ──✗── tests
    config.ENV_FILE ──▶ a file that doesn't exist   no key = no paid call, no "passes only on my laptop"
    auth._cfg / inbox_routes._cfg ──▶ "" (empty)     login and inbox OFF; a test that needs a value patches again
    a test that needs a setting uses monkeypatch.setenv
"""

import pytest

from app import config


@pytest.fixture(autouse=True)
def _no_env_file(tmp_path_factory, monkeypatch):
    monkeypatch.setattr(config, "ENV_FILE", tmp_path_factory.getbasetemp() / "no.env")
    config.settings.cache_clear()
    yield
    config.settings.cache_clear()


@pytest.fixture(autouse=True)
def _login_and_inbox_off(monkeypatch):
    from app import auth
    from app.api import inbox_routes

    monkeypatch.setattr(auth, "_cfg", lambda key: "")
    monkeypatch.setattr(inbox_routes, "_cfg", lambda key: "")
