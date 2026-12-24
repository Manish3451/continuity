"""Email follow-up routes (Sprint C1, drafts only). Continuity never sends the email itself.

    GET  /api/tasks/{task_id}/email       ──▶ followup/email.build_draft() ──▶ EmailDraft
    POST /api/tasks/{task_id}/email/sent  ──▶ audit "email_marked_sent", task OPEN/RETRY → WAITING_DOCUMENT
                                               ──▶ {"task": FollowUpTask, "load": LoadDetail}

A separate router from routes.py, included in app/main.py.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api import service
from app.followup.email import build_draft
from app.followup.models import FollowUpTask, TaskStatus
from app.store import LoadState, get_store

router = APIRouter(prefix="/api")

# Marking an email as sent moves only these to "waiting". A task that needs a person or is
# already resolved keeps its status: an email does not settle anything by itself.
WAIT_AFTER_EMAIL = {TaskStatus.OPEN, TaskStatus.RETRY}


class SentBody(BaseModel):
    to: str = ""  # what the person actually sent (they may have edited the draft)
    subject: str = ""
    user: str = "you"


def _task(task_id: str) -> tuple[LoadState, FollowUpTask]:
    found = get_store().find_task(task_id)
    if found is None:
        raise HTTPException(404, f"no task {task_id}")
    return found


@router.get("/tasks/{task_id}/email")
def email_draft(task_id: str) -> dict:
    """A chase email for this task, built from templates and the load's papers."""
    state, task = _task(task_id)
    return build_draft(task, state).to_dict()


@router.post("/tasks/{task_id}/email/sent")
def email_sent(task_id: str, body: SentBody | None = None) -> dict:
    """The person says they sent the email. Log it, and wait for the reply."""
    body = body or SentBody()
    state, task = _task(task_id)
    draft = build_draft(task, state)
    before = task.status
    if task.status in WAIT_AFTER_EMAIL:
        task.status = TaskStatus.WAITING_DOCUMENT
    state.log(f"user:{body.user}", "email_marked_sent", task_id=task.id, code=task.exception_code,
              to=body.to or draft.to, subject=body.subject or draft.subject,
              status_before=str(before), status_after=str(task.status))
    get_store().save(state)
    return {"task": task.model_dump(mode="json"), "load": service.detail(state)}
