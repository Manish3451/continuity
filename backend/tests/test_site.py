"""What each URL serves: the marketing site at /, the React app at /app/, the API at /api.

    /                  site/index.html          (marketing home)
    /how-it-works.html site/how-it-works.html
    /app/              backend/static/index.html (React app; hash routes /app/#/loads/LD-1042)
    /api/...           the JSON API, unchanged
"""

import pytest
from fastapi.testclient import TestClient

from app import main


@pytest.fixture
def client(tmp_path, monkeypatch):
    # A fake React build, so this test does not need `npm run build` (CI's backend job has no static/).
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text('<!doctype html><div id="root"></div><script src="/app/assets/app.js">')
    (tmp_path / "assets" / "app.js").write_text("console.log('app')")
    monkeypatch.setattr(main, "STATIC", tmp_path)
    return TestClient(main.app)


def test_home_is_the_marketing_site(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "Book a demo" in r.text and 'href="/app/"' in r.text


def test_site_pages_and_css(client):
    for page in ("how-it-works.html", "voice.html", "services.html", "results.html", "demo.html"):
        r = client.get(f"/{page}")
        assert r.status_code == 200, page
        assert "Continuity" in r.text
    assert client.get("/css/site.css").status_code == 200


def test_app_serves_the_react_index(client):
    r = client.get("/app/")
    assert r.status_code == 200 and 'id="root"' in r.text
    assert client.get("/app/assets/app.js").text == "console.log('app')"
    assert 'id="root"' in client.get("/app/loads/LD-1042").text  # unknown app paths fall back to the index
    assert client.get("/app", follow_redirects=False).headers["location"] == "/app/"


def test_unknown_and_escaping_paths_are_404(client):
    assert client.get("/no-such-page.html").status_code == 404
    assert client.get("/api/no-such-route").status_code == 404
    assert client.get("/..%2F..%2Fpyproject.toml").status_code == 404


def test_api_and_docs_still_work(client):
    assert client.get("/api/health").status_code == 200
    assert client.get("/docs").status_code == 200
