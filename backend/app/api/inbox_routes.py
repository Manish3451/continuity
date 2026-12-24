"""HTTP side of the document inbox (logic in app/integrations/inbox.py). Docs: docs/LOGIN_AND_INBOX.md.

    email provider / script                      Continuity
    POST /api/inbox/email     raw .eml  ───────▶ check X-Inbox-Secret   (INBOX_SECRET unset → 503,
    POST /api/inbox/webhook   JSON      ───────▶                          missing/wrong → 401)
                                                  └─ Message-ID seen before? → {"duplicate": true}
                                                  └─ service.ingest(attachments, actor="email:<from>")
                                                  ◀── BatchSummary + {"email": {...}, "duplicate": false}

These routes are NOT behind the optional Supabase login (app/auth.py): a mail provider cannot sign in
with Google, so it proves itself with the shared secret instead.
"""

from __future__ import annotations

import base64
import binascii
import hmac
from email.utils import parseaddr
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app import config
from app.api import service
from app.integrations import inbox
from app.store import get_store

router = APIRouter(prefix="/api/inbox")

MAX_BYTES = 30_000_000  # about 25 MB of attachments once base64 is decoded; bigger emails are refused


def _cfg(key: str) -> str:
    """One setting from .env (tests replace this function)."""
    return config.get(key)


def check_secret(x_inbox_secret: Annotated[str | None, Header()] = None) -> None:
    """Safe default: no INBOX_SECRET in .env means the inbox is switched off."""
    expected = _cfg("INBOX_SECRET")
    if not expected:
        raise HTTPException(503, "inbox not configured")
    if not x_inbox_secret or not hmac.compare_digest(x_inbox_secret.encode(), expected.encode()):
        raise HTTPException(401, "bad or missing X-Inbox-Secret")


def _run(mail: inbox.Email) -> dict:
    """Ingest the attachments once per Message-ID."""
    store = get_store()
    empty = {"loads": [], "dropped": [], "unassigned": [], "files": []}
    if inbox.seen(store, mail.message_id):
        return {**empty, "email": mail.meta(), "duplicate": True}
    out = service.ingest(store, mail.files, actor=f"email:{mail.sender or 'unknown'}") if mail.files else empty
    inbox.remember(store, mail.message_id, mail.sender)
    return {**out, "email": mail.meta(), "duplicate": False}


@router.post("/email", dependencies=[Depends(check_secret)])
async def email(request: Request) -> dict:
    """A raw email: either the body itself (Content-Type: message/rfc822) or a multipart upload of a .eml."""
    kind = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if kind == "multipart/form-data":
        form = await request.form()
        upload = form.get("file")
        if upload is None or isinstance(upload, str):
            raise HTTPException(400, "send the .eml as a multipart field named 'file'")
        raw = await upload.read()
    elif kind in ("message/rfc822", "application/octet-stream", "text/plain"):
        raw = await request.body()
    else:
        raise HTTPException(415, "send message/rfc822 or a multipart .eml upload")
    if not raw:
        raise HTTPException(400, "empty email")
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "email too large")
    return _run(inbox.parse_email(raw))


class Attachment(BaseModel):
    filename: str
    content_base64: str
    content_type: str = ""
    content_id: str = ""  # set for inline images (e.g. a logo in the signature)


class InboundEmail(BaseModel):
    """A generic inbound-email webhook body. Postmark, SendGrid and Mailgun each send something close
    to this; a small adapter per provider maps their field names onto it (docs/LOGIN_AND_INBOX.md)."""

    model_config = ConfigDict(populate_by_name=True)

    sender: str = Field(alias="from")
    subject: str = ""
    date: str = ""
    message_id: str = ""
    attachments: list[Attachment] = Field(default_factory=list)


@router.post("/webhook", dependencies=[Depends(check_secret)])
def webhook(body: InboundEmail) -> dict:
    mail = inbox.Email(sender=parseaddr(body.sender)[1].lower(), subject=body.subject, date=body.date,
                       message_id=body.message_id.strip())
    total = 0
    for i, a in enumerate(body.attachments, start=1):
        try:
            data = base64.b64decode(a.content_base64, validate=True)
        except (binascii.Error, ValueError) as e:
            raise HTTPException(400, f"attachment {a.filename!r} is not valid base64") from e
        total += len(data)
        if total > MAX_BYTES:
            raise HTTPException(413, "attachments too large")
        name = inbox.attachment_name(a.filename, a.content_type, i)
        kept = inbox.pick(name, a.content_type, data, inline=bool(a.content_id))
        if isinstance(kept, str):
            mail.skipped.append({"filename": name, "reason": kept})
        else:
            mail.files[inbox.unique_name(kept[0], mail.files)] = kept[1]
    if not mail.message_id:
        mail.message_id = inbox.files_fingerprint(mail.files)
    return _run(mail)
