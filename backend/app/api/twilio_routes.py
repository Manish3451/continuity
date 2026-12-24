"""HTTP routes for the phone bridge (app/integrations/twilio_voice.py, docs/PHONE.md).

    browser ── POST /api/tasks/{task_id}/phone ──▶ start_phone_call()   503 not configured, 400 bad number
    Twilio  ── POST /api/twilio/voice/{call_id}  ─▶ on_answer()  ─▶ TwiML
    Twilio  ── POST /api/twilio/gather/{call_id} ─▶ on_speech()  ─▶ TwiML
    Twilio  ── POST /api/twilio/status/{call_id} ─▶ on_status()  ─▶ 204

The three Twilio routes check X-Twilio-Signature first (missing or wrong → 403). The URL that was
signed is CONTINUITY_PUBLIC_URL + path, because behind ngrok or a proxy our own request.url differs.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from app.integrations import twilio_voice as tv
from app.store import get_store

router = APIRouter(prefix="/api")


class PhoneBody(BaseModel):
    brain: str = "auto"  # "auto" = the free keyword brain unless CALL_BRAIN=llm in .env


def _xml(twiml: str) -> Response:
    return Response(twiml, media_type="application/xml")


@router.post("/tasks/{task_id}/phone")
def start_phone_call(task_id: str, body: PhoneBody | None = None) -> dict:
    try:
        return tv.start_phone_call(get_store(), task_id, (body or PhoneBody()).brain)
    except tv.PhoneNotConfigured as e:
        raise HTTPException(503, str(e)) from e
    except KeyError as e:
        raise HTTPException(404, f"no task {task_id}") from e
    except tv.BadNumber as e:
        raise HTTPException(400, str(e)) from e
    except tv.PhoneError as e:
        raise HTTPException(502, str(e)) from e


async def twilio_form(request: Request, x_twilio_signature: str | None = Header(default=None)) -> dict[str, str]:
    """The webhook's form fields, but only if Twilio really signed them."""
    token = tv._cfg("TWILIO_AUTH_TOKEN")
    if not token:
        raise HTTPException(503, "phone not configured")
    url = tv.public_url() + request.url.path + (f"?{request.url.query}" if request.url.query else "")
    form = await request.form()
    params = [(k, str(v)) for k, v in form.multi_items()]
    if not tv.signature_ok(token, url, params, x_twilio_signature):
        raise HTTPException(403, "bad or missing X-Twilio-Signature")
    return {k: v for k, v in params}


TwilioForm = Annotated[dict[str, str], Depends(twilio_form)]


@router.post("/twilio/voice/{call_id}", include_in_schema=False)
def twilio_voice(call_id: str, form: TwilioForm) -> Response:
    return _xml(tv.on_answer(get_store(), call_id))


@router.post("/twilio/gather/{call_id}", include_in_schema=False)
def twilio_gather(call_id: str, form: TwilioForm) -> Response:
    return _xml(tv.on_speech(get_store(), call_id, form.get("SpeechResult", "")))


@router.post("/twilio/status/{call_id}", include_in_schema=False)
def twilio_status(call_id: str, form: TwilioForm) -> Response:
    tv.on_status(get_store(), call_id, form.get("CallStatus", ""))
    return Response(status_code=204)
