# Build contract (parallel build, 2026-12-19)

Four builders work at the same time. Each owns its files and codes against the interfaces below.
Shared types: `backend/app/followup/models.py` (do not change field names; adding optional fields is OK).
Existing code to reuse: `app/models.py`, `app/rules.py`, `app/pipeline.py`, `app/extraction/*`, `app/samples.py`.

## Global rules
- **No real paid API calls** (OpenRouter, Jev, anything billed). Tests fake HTTP with `httpx.MockTransport`. Paid runs happen later with the user's OK.
- Never read, print or commit `.env`. Keys come from `app.config.get("NAME")`.
- Python 3.12, `cd backend && uv run pytest -q` and `uv run ruff check .` must pass. Don't add dependencies (all needed ones are installed: fastapi, uvicorn, python-multipart, pypdfium2, pillow, rapidocr, onnxruntime, httpx, pandas…). If one is truly missing, say so in your report instead.
- Don't run `git commit`/`push`; the coordinator commits.
- Synthetic data is labelled synthetic. Write only real measured numbers.
- Code is read by a beginner: short functions, a docstring with a small ASCII diagram at the top of each module, plain names.

## Ownership
| builder | owns (create/edit) | must not edit |
|---|---|---|
| **A: backend + API** | `app/followup/tasks.py`, `app/followup/resolve.py`, `app/store.py`, `app/packet.py`, `app/demo.py`, `app/api/*`, `app/main.py`, `tests/test_followup.py`, `tests/test_api.py` | `app/calls/*`, `app/extraction/*`, `frontend/*` |
| **B: call agent** | `app/calls/*`, `tests/test_calls.py`, `eval/calls_run.py` | everything else |
| **C: extraction E4+E5** | `app/extraction/verify.py`, `app/extraction/router.py`, `app/extraction/ocr.py`, `app/extraction/vlm.py`, edits to `app/extraction/parsers.py` and `app/extraction/extract.py` (only to call verify), new functions appended to `app/samples.py` (scans), `tests/test_verify.py`, `tests/test_ocr.py`, `eval/scan_run.py` | `app/api/*`, `app/calls/*`, `app/followup/*`, `frontend/*` |
| **D: frontend** | `frontend/*` (Vite builds into `backend/static/`) | all of `backend/` |

## B → A: the call session interface (`app/calls/session.py`)

```python
class CallSession:
    def __init__(self, task: FollowUpTask, load_summary: str, brain: str = "auto",
                 llm: LLMClient | None = None, mode: str = "text"): ...
        # brain: "auto" (= "llm" if LLM_API_KEY is set, else "keyword"), "llm", "keyword"
    record: CallRecord                      # live record: turns, confirmations, status
    def start(self) -> str: ...             # agent's opening line (also appended to record.turns)
    def turn(self, party_text: str) -> TurnResult: ...   # party speaks → agent replies (+ new confirmations)
    def end(self) -> CallRecord: ...        # hang up (status "ended", outcome set)

def simulate_call(task: FollowUpTask, load_summary: str, persona: str, brain: str = "auto",
                  llm: LLMClient | None = None) -> CallRecord: ...
PERSONAS: dict[str, str]   # id -> one-line description. Must include:
                           # "cooperative", "busy_callback", "disputes", "wrong_person", "no_answer"
```
Every `Confirmation.quote` must be a substring (case/space-insensitive) of the party turn at `turn_index`; the session rejects any that isn't. Confirmation types must be in `task.allowed`.

## A: follow-up + resolution
- `tasks.py`: `tasks_for(result: LoadResult, bundle: LoadBundle) -> list[FollowUpTask]`: one task per BLOCK exception that has an `ALLOWED` entry; contact from the rate con dispatcher; `facts` = the exception's evidence numbers + load id + carrier; `ask` in plain English.
- `resolve.py`: `apply_confirmation(state, task, confirmation) -> list[AuditEvent]`:
  - `DETENTION_ACCEPTED` amount ≤ allowed → detention claim set to that amount, exception resolved, task RESOLVED.
  - `POD_WILL_SEND`/`RECEIPT_WILL_SEND`/`WILL_SEND_SIGNED_TIMES` → task WAITING_DOCUMENT (due date if given).
  - `POD_SENT` → WAITING_DOCUMENT (resolves when the document is uploaded and the rules pass).
  - `DETENTION_DISPUTED`, `DAMAGE_DETAILS`, `ESCALATE`, `POD_UNAVAILABLE` → NEEDS_HUMAN.
  - `NO_ANSWER`, `CALLBACK` → RETRY (attempts += 1). `WRONG_CONTACT` → update contact, RETRY.
  - Then re-run `reconcile` on the updated bundle.
- Uploading new documents for an existing load merges into its bundle and re-runs the rules (a POD arriving resolves POD_MISSING).
- A person can resolve any exception with a note (`user:<name>` in the audit trail).

## A → D: HTTP API (FastAPI, JSON, all under `/api`)
Frontend is served by the backend at `/` from `backend/static/` (SPA fallback to index.html).

| method + path | body | returns |
|---|---|---|
| GET `/api/health` | | `{"llm": bool, "jev": bool, "vlm": bool, "ocr": bool, "brain": "llm"\|"keyword", "earshot": bool, "phone_ready": bool}` (keys present, never values) |
| POST `/api/demo/reset` | | `BatchSummary`: clears the store and loads synthetic demo loads |
| POST `/api/upload` | multipart `files` (many) | `BatchSummary` |
| GET `/api/loads` | | `LoadSummary[]` |
| GET `/api/loads/{load_id}` | | `LoadDetail` |
| GET `/api/loads/{load_id}/documents/{filename}` | | the original file bytes (for preview) |
| GET `/api/loads/{load_id}/documents/{filename}/text` | | `DocumentText`: the file as Continuity read it (Sprint A) |
| GET `/api/followups` | | `FollowUpRow[]`: every task on every load, open first (Sprint A) |
| POST `/api/loads/{load_id}/exceptions/{code}/resolve` | `{"note": str, "user": str}` | `LoadDetail` |
| GET `/api/loads/{load_id}/packet.pdf` | | audit packet PDF |
| GET `/api/personas` | | `[{"id","description"}]` |
| POST `/api/tasks/{task_id}/calls` | `{"mode": "text"\|"voice"}` | `{"call": CallRecord, "agent_text": str}` |
| POST `/api/calls/{call_id}/turn` | `{"text": str}` | `{"agent_text", "done", "confirmations": Confirmation[], "call": CallRecord, "load": LoadDetail}` |
| POST `/api/calls/{call_id}/end` | | `{"call": CallRecord, "load": LoadDetail}` |
| POST `/api/tasks/{task_id}/simulate` | `{"persona": str}` | `{"call": CallRecord, "load": LoadDetail}` |
| POST `/api/tasks/{task_id}/earshot` | | `{"job_id", "url"}`; 502 if Earshot is unreachable, 503 if not configured (docs/EARSHOT_HANDOFF.md) |
| POST `/api/integrations/earshot/events` | Earshot event, header `X-Handoff-Secret` | `{"ok": true, ...}`; 401 bad secret, 503 not configured, 404 unknown job |
| POST `/api/tasks/{task_id}/phone` | optional `{"brain": "auto"\|"keyword"\|"llm"}` | `{"call": CallRecord (mode "phone"), "twilio_sid": str}`; 503 phone not configured, 404 no task, 400 bad / non-US / demo number, 502 Twilio refused (docs/PHONE.md) |
| POST `/api/twilio/voice/{call_id}` | Twilio form, header `X-Twilio-Signature` | TwiML: disclosure + opening `<Say>`, `<Gather input="speech">`; 403 bad signature (Twilio only) |
| POST `/api/twilio/gather/{call_id}` | Twilio form (`SpeechResult`), signed | TwiML: reply `<Say>` + `<Gather>`, or goodbye + `<Hangup/>`; 403 bad signature (Twilio only) |
| POST `/api/twilio/status/{call_id}` | Twilio form (`CallStatus`), signed | 204; no-answer/busy/failed/canceled → NO_ANSWER (task RETRY), completed mid-call → call ended (Twilio only) |

Shapes:
```
BatchSummary  = {"loads": LoadSummary[], "dropped": str[], "unassigned": str[],
                 "files": [{"filename","doc_type","in_scope","classifier","errors": str[],
                            "parser", "scope_score": float|null, "fields": int, "pages": int}]}
LoadSummary   = {"load_id","customer","carrier","status": "ready_to_bill"|"exceptions",
                 "open_exceptions": int, "open_tasks": int, "customer_total","carrier_total","margin",
                 "at_risk": float,   # money held up by open BLOCK exceptions (customer total if blocked)
                 "held_total": float, "ready_total": float,   # per line: only the lines really blocked
                 "updated_at"}
LoadDetail    = {"summary": LoadSummary,
                 "exceptions": [{"code","severity","message","evidence","follow_up",
                                 "resolved": bool, "resolution": str|null, "task_id": str|null}],
                 "customer_invoice": [{"description","amount"}], "carrier_pay": [{"description","amount"}],
                 "documents": [{"filename","doc_type","parser","in_scope","classifier",
                                "fields": {name: {"value","source","evidence": {"page","line","quote"}|null}},
                                "errors": str[]}],
                 "tasks": FollowUpTask[], "calls": CallRecord[], "audit": AuditEvent[],
                 "line_items": LineItem[], "checks": Check[], "activity": [{"at","actor","action","text"}]}
LineItem      = {"kind": "linehaul"|"detention"|"lumper"|"other",
                 "customer": {"description","amount"}|null, "carrier": {"description","amount"}|null,
                 "margin": float, "status": "ready"|"held"|"confirmed", "held_by": str[], "resolved_by": str|null,
                 "evidence": [{"document","doc_type","field","value","page","line","quote"}],
                 "confirmations": [{"type","quote","by","at","value"}]}
Check         = {"rule","name","status": "passed"|"held"|"warning"|"resolved","codes": str[],"messages": str[]}
FollowUpRow   = {"task_id","load_id","exception_code","ask","status","attempts","due","contact",
                 "amount": float|null,"message","last_quote","created_at"}
DocumentText  = {"filename","doc_type","parser","in_scope","pages": [{"number","needs_ocr",
                 "lines": [{"number","text","confidence"}]}],"fields": [{"name","value","source","page","line","quote"}]}
```
Which exception holds which line: `LINEHAUL_MISMATCH` → linehaul, `LUMPER_*` → lumper, `DETENTION_*` → detention,
any other BLOCK → every line, WARN → nothing (app/api/views.py).
Datetimes are ISO strings. Money is a number (USD).

## C: extraction E4 + E5 (the Azure alternative)
- No Azure / LLMWhisperer accounts. Alternatives: **RapidOCR** (local, free: lines + boxes + confidence) for scans and photos, and a **vision LLM via OpenRouter** (existing `LLM_API_KEY`) for handwriting/stamps/low-confidence pages. PDF pages render to PNG with pypdfium2.
- Parser chains become e.g. `pdf: [pypdf, rapidocr, vlm]`, `image: [rapidocr, vlm]`; Azure/LLMWhisperer slots stay as not-configured.
- `verify.py`: a value must be supported by its quote (the number/date/name actually appears in the quoted line), else rejected; low OCR confidence → flag. Called from `extract.py`.
- `router.py`: records parser success per document type (Toolwise idea) and can reorder chains.

## Sprint C1: email follow-up (drafts only)
Continuity writes the chase email; a person sends it from their own mail app. Nothing is sent by the server.
Router: `backend/app/api/email_routes.py`. Templates: `backend/app/followup/email.py` (no LLM: fixed templates,
numbers from `task.facts`, quotes from the load's documents).

| method + path | body | returns |
|---|---|---|
| GET `/api/tasks/{task_id}/email` | | `EmailDraft`; 404 unknown task |
| POST `/api/tasks/{task_id}/email/sent` | optional `{"to": str, "subject": str, "user": str}` (what was really sent) | `{"task": FollowUpTask, "load": LoadDetail}`; 404 unknown task |

```
EmailDraft = {"to": str,        # dispatcher email from the rate con, "" if unknown
              "subject": str,   # "LD-1043: signed POD needed"
              "body": str,      # plain text, "\n" line breaks, ends with a signature placeholder
              "mailto": str}    # "mailto:<to>?subject=...&body=..." (RFC 6068, %20 spaces, %0D%0A breaks)
```
Templates: `POD_MISSING`, `POD_UNSIGNED`, `OSD_NOTED`, `LINEHAUL_MISMATCH`, `LUMPER_*`, `DETENTION_*`,
`RATE_CON_MISSING`, and a generic fallback (also used when a template's numbers are missing).
Mark as sent: adds audit event `email_marked_sent` (actor `user:<user>`, detail `task_id, code, to, subject,
status_before, status_after`) and moves the task from `open`/`retry` to `waiting_document`. Other statuses stay.

## Sprint D: email inbox + optional login (2026-12-24)

| method + path | body | returns |
|---|---|---|
| GET `/api/health` | | adds `"auth_required": bool`; when login is on and `SUPABASE_URL` is set, also `"supabase_url"` and `"supabase_anon_key"` (both public by design) |
| POST `/api/inbox/email` | raw email: body with `Content-Type: message/rfc822`, or multipart field `file` (.eml); header `X-Inbox-Secret` | `BatchSummary` + `"email": {"from","subject","date","message_id","attachments": str[],"skipped": [{"filename","reason"}]}` + `"duplicate": bool` |
| POST `/api/inbox/webhook` | `{"from", "subject"?, "date"?, "message_id"?, "attachments": [{"filename","content_base64","content_type"?,"content_id"?}]}`; header `X-Inbox-Secret` | same as `/api/inbox/email` |

Inbox (`app/api/inbox_routes.py`, `app/integrations/inbox.py`):
- `INBOX_SECRET` unset → 503 `"inbox not configured"`; header missing or wrong → 401 (constant-time compare).
- Keeps PDF, JPG/PNG, CSV; TIFF is converted to one PDF; HEIC and other types are listed in `skipped`. Inline images under 10 KB (signature logos) are skipped.
- Ingested with actor `email:<from address>`. The same Message-ID (or, without one, the same content hash) is ingested once; repeats return `"duplicate": true` and empty lists. Ids are kept in SQLite table `inbox_messages`.
- 413 over ~30 MB, 415 wrong content type, 400 bad base64.
- The webhook JSON is a generic shape: Postmark / SendGrid / Mailgun inbound parse need a small adapter that renames their fields.

Login (`app/auth.py`), OFF unless `SUPABASE_JWT_SECRET` is set:
- Every `/api` route needs `Authorization: Bearer <Supabase access token>` except `/api/health`, `/api/inbox/*` and `/api/integrations/*` (those have their own secrets). GET requests may pass `?access_token=` instead (for plain links: document preview, packet PDF).
- Token check: HS256 signature with `SUPABASE_JWT_SECRET`, `exp` not passed, `aud == "authenticated"`. Missing/invalid/expired → 401 with `WWW-Authenticate: Bearer`.
- `ALLOWED_EMAILS` (comma-separated, case-insensitive): if set, a valid token whose `email` is not listed → 403 `"this account is not invited"`.

## In-app voice call (2026-12-24)
`POST /api/tasks/{task_id}/earshot` now returns `{"job_id", "url", "ws_url"}`. `ws_url` is Earshot's live-call
socket (`wss://<EARSHOT_URL host>/ws/duplex`). The Call page opens it itself with `?code=<Supabase access token>`
(the same Google login as Earshot), sends `{"type": "start", "case": "freight_followup", "awb": job_id, "voice": v}`
with `v` one of `us_female, us_male, us_female_2, us_male_2, uk_female, uk_male`, then streams the mic (16 kHz PCM)
and plays the agent's voice (24 kHz PCM). Confirmations still come back by the webhook. The old "open Earshot in a
new tab" button is gone; `url` is kept for debugging.

Login: with `SUPABASE_URL` + `SUPABASE_ANON_KEY` set (and no `SUPABASE_JWT_SECRET`), tokens are checked with the
project's public keys (ES256, `{SUPABASE_URL}/auth/v1/.well-known/jwks.json`), issuer `{SUPABASE_URL}/auth/v1`.
