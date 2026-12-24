"""The web app: the marketing site at /, the JSON API under /api, and the built React app at /app/.

    uvicorn app.main:app
      ├─ /api/...      app/api/routes.py   (behind app/auth.py's optional Supabase login)
      ├─ /api/tasks/{id}/email[/sent]   app/api/email_routes.py
      ├─ /api/twilio/... + /api/tasks/{id}/phone   app/api/twilio_routes.py (phone; Twilio-signed webhooks)
      ├─ /api/inbox/.. app/api/inbox_routes.py (own shared secret, no login)
      ├─ /docs         FastAPI's automatic API page
      ├─ /app/...      backend/static/<file>, or static/index.html (the React app; hash routes /app/#/loads/..)
      └─ /, /<page>.html   site/ (the static marketing site: home, how it works, voice, services, demo)

Run:  cd backend && uv run uvicorn app.main:app --port 8000
"""

from __future__ import annotations

from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse

from app.api import inbox_routes
from app.api.email_routes import router as email_router
from app.api.routes import router
from app.api.twilio_routes import router as twilio_router
from app.auth import require_user

BACKEND = Path(__file__).resolve().parents[1]
STATIC = BACKEND / "static"  # `npm run build` writes the React app here (vite base "/app/")
# The marketing site: repo-root/site when run from a checkout, /app/site inside the Docker / Modal image.
SITE = next((d for d in (BACKEND / "site", BACKEND.parent / "site") if d.is_dir()), BACKEND.parent / "site")

app = FastAPI(title="Continuity AI", description="Back-office desk for freight brokers: chase & confirm.")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["*"],
                   allow_headers=["*"])
login = [Depends(require_user)]  # no-op unless SUPABASE_JWT_SECRET is set; skips app/auth.py OPEN_PREFIXES
app.include_router(router, dependencies=login)
app.include_router(email_router, dependencies=login)  # /api/tasks/{id}/email, /email/sent (drafts only)
app.include_router(twilio_router, dependencies=login)  # /api/tasks/{id}/phone + /api/twilio/* (docs/PHONE.md)
app.include_router(inbox_routes.router)


def _file_in(root: Path, path: str) -> Path | None:
    """root/path if it is a real file inside root (no `..` escapes), else None."""
    if not path or not root.is_dir():
        return None
    file = (root / path).resolve()
    return file if file.is_file() and file.is_relative_to(root.resolve()) else None


@app.get("/app", include_in_schema=False)
def app_no_slash() -> RedirectResponse:
    return RedirectResponse("/app/")


@app.get("/app/{path:path}", include_in_schema=False)
def frontend(path: str) -> FileResponse:
    """Serve the built React app. Checked on every request, so a fresh `npm run build` needs no restart."""
    if file := _file_in(STATIC, path):
        return FileResponse(file)
    index = STATIC / "index.html"
    if not index.is_file():
        raise HTTPException(404, "frontend not built")
    return FileResponse(index)  # the app uses hash routes (/app/#/loads/LD-1042), so this is the fallback


@app.get("/{path:path}", include_in_schema=False)
def site(path: str) -> FileResponse:
    """Serve the static marketing site: `/` is site/index.html, `/voice.html` is site/voice.html, and so on."""
    if path.startswith("api/"):
        raise HTTPException(404, "not found")
    file = _file_in(SITE, path or "index.html") or _file_in(SITE, f"{path.rstrip('/')}/index.html")
    if not file:
        raise HTTPException(404, "not found")
    return FileResponse(file)
