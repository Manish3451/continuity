"""The HTTP API, exactly as in docs/CONTRACT.md. Every route is a thin wrapper around service.py.

    browser ──HTTP──▶ routes.py ──▶ service.py / resolve.py / packet.py ──▶ store (SQLite)

    /api/health   /api/demo/reset   /api/upload   /api/loads[/{id}[/documents|/exceptions|/packet.pdf]]
    /api/followups   /api/loads/{id}/documents/{f}/text   (Sprint A, app/api/views.py)
    /api/personas   /api/tasks/{id}/calls   /api/calls/{id}/turn|end   /api/tasks/{id}/simulate
    /api/tasks/{id}/earshot   /api/integrations/earshot/events   (app/integrations/earshot.py)
"""

from __future__ import annotations

import importlib.util
import mimetypes
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from app import auth, config
from app.api import service, views
from app.demo import reset_demo
from app.followup.resolve import resolve_manually
from app.integrations import earshot, twilio_voice
from app.packet import build_packet
from app.store import LoadState, get_store

router = APIRouter(prefix="/api")


class ResolveBody(BaseModel):
    note: str = ""
    user: str = "unknown"


class CallBody(BaseModel):
    mode: str = "text"
    brain: str = "auto"


class TurnBody(BaseModel):
    text: str


class SimulateBody(BaseModel):
    persona: str
    brain: str = "auto"


def _load(load_id: str) -> LoadState:
    state = get_store().get(load_id)
    if state is None:
        raise HTTPException(404, f"no load {load_id}")
    return state


@router.get("/health")
def health() -> dict:
    """Which keys are present (never their values), which free tools are installed, and whether
    sign-in is on (plus the public Supabase URL and anon key the browser needs to start it)."""
    llm = bool(config.get("LLM_API_KEY"))
    return {"llm": llm, "jev": bool(config.get("TYPESAFE_API_KEY")), "vlm": llm and config.get("VLM_ENABLED") == "1",
            "ocr": importlib.util.find_spec("rapidocr") is not None, "brain": service.pick_brain("auto"),
            "earshot": earshot.reachable(), "phone_ready": twilio_voice.phone_ready(),
            **auth.public_config()}


@router.post("/demo/reset")
def demo_reset() -> dict:
    service.LIVE.clear()
    return reset_demo(get_store())


@router.post("/upload")
async def upload(files: Annotated[list[UploadFile], File()]) -> dict:
    data = {f.filename or "unnamed": await f.read() for f in files}
    return service.ingest(get_store(), data, actor="user:upload")


@router.get("/loads")
def list_loads() -> list[dict]:
    return [service.summary(s) for s in get_store().all()]


@router.get("/loads/{load_id}")
def load_detail(load_id: str) -> dict:
    return service.detail(_load(load_id))


@router.get("/loads/{load_id}/documents/{filename}")
def document(load_id: str, filename: str) -> Response:
    data = get_store().get_file(_load(load_id).load_id, filename)
    if data is None:
        raise HTTPException(404, f"no document {filename}")
    media = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    return Response(data, media_type=media, headers={"Content-Disposition": f'inline; filename="{filename}"'})


@router.get("/loads/{load_id}/documents/{filename}/text")
def document_text(load_id: str, filename: str) -> dict:
    """The file as Continuity read it: numbered lines per page, and the line each field came from."""
    out = views.document_text(get_store(), _load(load_id), filename)
    if out is None:
        raise HTTPException(404, f"no document {filename}")
    return out


@router.get("/followups")
def followups() -> list[dict]:
    """Every follow-up task on every load, open ones first."""
    return views.followups(get_store())


@router.post("/loads/{load_id}/exceptions/{code}/resolve")
def resolve(load_id: str, code: str, body: ResolveBody) -> dict:
    state = _load(load_id)
    try:
        resolve_manually(state, code, body.user, body.note)
    except KeyError as e:
        raise HTTPException(404, f"{load_id} has no exception {code}") from e
    get_store().save(state)
    return service.detail(state)


@router.get("/loads/{load_id}/packet.pdf")
def packet(load_id: str) -> Response:
    pdf = build_packet(_load(load_id))
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{load_id}_audit_packet.pdf"'})


@router.get("/personas")
def personas() -> list[dict]:
    return [{"id": k, "description": v} for k, v in service.personas().items()]


@router.post("/tasks/{task_id}/calls")
def start_call(task_id: str, body: CallBody) -> dict:
    try:
        record, agent_text = service.start_call(get_store(), task_id, body.mode, body.brain)
    except KeyError as e:
        raise HTTPException(404, f"no task {task_id}") from e
    return {"call": record.model_dump(mode="json"), "agent_text": agent_text}


@router.post("/calls/{call_id}/turn")
def call_turn(call_id: str, body: TurnBody) -> dict:
    try:
        return service.call_turn(get_store(), call_id, body.text)
    except KeyError as e:
        raise HTTPException(404, f"no active call {call_id}") from e


@router.post("/calls/{call_id}/end")
def call_end(call_id: str) -> dict:
    try:
        return service.end_call(get_store(), call_id)
    except KeyError as e:
        raise HTTPException(404, f"no active call {call_id}") from e


@router.post("/tasks/{task_id}/simulate")
def simulate(task_id: str, body: SimulateBody) -> dict:
    if body.persona not in service.personas():
        raise HTTPException(400, f"unknown persona {body.persona}")
    try:
        return service.simulate(get_store(), task_id, body.persona, body.brain)
    except KeyError as e:
        raise HTTPException(404, f"no task {task_id}") from e


router.include_router(earshot.router)  # POST /api/tasks/{id}/earshot, POST /api/integrations/earshot/events
