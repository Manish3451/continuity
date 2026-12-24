"""The web app: the JSON API under /api, and the built frontend at /.

    uvicorn app.main:app
      ├─ /api/...      app/api/routes.py
      ├─ /api/tasks/{id}/email[/sent]   app/api/email_routes.py
      ├─ /api/twilio/... + /api/tasks/{id}/phone   app/api/twilio_routes.py (phone calls)
      ├─ /docs         FastAPI's automatic API page
      └─ /anything     backend/static/<file>, or static/index.html (single-page app fallback)

Run:  cd backend && uv run uvicorn app.main:app --port 8000
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.api.email_routes import router as email_router
from app.api.routes import router
from app.api.twilio_routes import router as twilio_router

STATIC = Path(__file__).resolve().parents[1] / "static"

app = FastAPI(title="Continuity AI", description="Back-office desk for freight brokers: chase & confirm.")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["*"],
                   allow_headers=["*"])
app.include_router(router)
app.include_router(email_router)  # /api/tasks/{id}/email, /email/sent (drafts only)
app.include_router(twilio_router)  # /api/tasks/{id}/phone + /api/twilio/* (docs/PHONE.md)


@app.get("/{path:path}", include_in_schema=False)
def frontend(path: str) -> FileResponse:
    """Serve the built frontend. Checked on every request, so a fresh `npm run build` needs no restart."""
    if path.startswith("api/") or not STATIC.is_dir():
        raise HTTPException(404, "not found")
    file = (STATIC / path).resolve()
    if path and file.is_file() and file.is_relative_to(STATIC):
        return FileResponse(file)
    index = STATIC / "index.html"
    if not index.is_file():
        raise HTTPException(404, "frontend not built")
    return FileResponse(index)
