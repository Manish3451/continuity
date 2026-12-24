"""Continuity (FastAPI backend + the built React UI at /app/ + the marketing site at /) on Modal, next to Earshot.

    browser ─► continuity-app (this file: CPU, sleeps when idle) ─► Earshot (voice calls, its own Modal app)
                     │                                          ◄─ confirmations back (X-Handoff-Secret)
                     └ Volume continuity-data: /data/continuity.db (loads, files, audit log)

Deploy (from the repo root):
    cd frontend && npm run build && cd ..        # the UI is built into backend/static
    ~/.local/bin/modal deploy modal_app.py
Secrets live in the Modal secret "continuity-handoff" (HANDOFF_SECRET, shared with Earshot), never in this file.

Safe by default: no LLM key is given to this app, so nothing on the public URL can spend money
(uploads use the free label rules + local OCR, test calls use the free keyword agent).
Login is on: the same Google sign-in as Earshot (its Supabase project, invite-only). The URL and the publishable
key below are public by design (every Supabase web page ships them); tokens are checked with the project's
public keys (backend/app/auth.py), so no secret is needed here.
"""

from __future__ import annotations

from pathlib import Path

import modal

HERE = Path(__file__).parent
BACKEND = HERE / "backend"
EARSHOT_URL = "https://manishmandal192--earshot.us-east.modal.run"  # 05-earshot/modal_app.py
PUBLIC_URL = "https://manishmandal192--continuity.us-east.modal.run"  # this app (label below)

app = modal.App("continuity-app")
data = modal.Volume.from_name("continuity-data", create_if_missing=True)

image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install("uv")
    # The backend's libraries, exactly the versions in uv.lock (no dev tools).
    .add_local_file(BACKEND / "pyproject.toml", "/app/pyproject.toml", copy=True)
    .add_local_file(BACKEND / "uv.lock", "/app/uv.lock", copy=True)
    .run_commands(
        "cd /app && uv export --frozen --no-dev --no-hashes --no-emit-project -o requirements.txt"
        " && uv pip install --system -r requirements.txt"
    )
    .env(
        {
            "CONTINUITY_DATA_DIR": "/data",
            "EXTRACT_MODE": "rules",  # free: label rules + local OCR, no LLM
            "LLM_MAX_COST_USD": "0.0",
            "EARSHOT_URL": EARSHOT_URL,
            "CONTINUITY_PUBLIC_URL": PUBLIC_URL,
            "SUPABASE_URL": "https://ivjsidifuakmjybeewnv.supabase.co",  # Earshot's project (05-earshot/modal_app.py)
            "SUPABASE_ANON_KEY": "sb_publishable_7btE7J9qgXrgXPVT3pSqVQ_T9_1zhku",
            "PYTHONUNBUFFERED": "1",
        }
    )
    # Code and UI last: changing them rebuilds only these thin layers.
    .add_local_dir(BACKEND / "app", "/app/app", ignore=["__pycache__"])
    .add_local_dir(BACKEND / "static", "/app/static")  # the React app, served at /app/
    .add_local_dir(HERE / "site", "/app/site")  # the marketing site, served at /
)


@app.function(
    image=image,
    secrets=[modal.Secret.from_name("continuity-handoff")],
    volumes={"/data": data},
    cpu=1.0,
    memory=2048,  # OCR models need room
    scaledown_window=300,  # 5 min awake after use
    min_containers=0,  # sleeps when nobody uses it: costs nothing then
    max_containers=1,  # one copy: SQLite on the volume has one writer
    timeout=900,
)
@modal.concurrent(max_inputs=20)
@modal.asgi_app(label="continuity")
def web():
    import os
    import sys

    sys.path.insert(0, "/app")
    os.chdir("/app")
    from app.main import app as fastapi_app

    return fastapi_app
