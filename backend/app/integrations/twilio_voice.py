"""Phone bridge (Sprint E1): a real phone call through Twilio, driven by the SAME call brain as the text calls.

Guide for beginners: docs/PHONE.md. No Twilio SDK: plain httpx + a hand-written signature check.

    Continuity                         Twilio                              carrier's phone
    POST /api/tasks/{id}/phone
      └─ start_phone_call()
           ├─ service.start_call(mode="phone")   (same CallSession + brain as a typed call)
           └─ place_call() ── POST Calls.json ──▶ dials To ───────────────▶ rings
                                                  answered ◀──────────────── "hello?"
    POST /api/twilio/voice/{call_id}   ◀──────── "what do I say?"
      └─ TwiML: <Say> disclosure + opening line, <Gather input="speech">
    POST /api/twilio/gather/{call_id}  ◀──────── SpeechResult = what they said
      └─ service.call_turn(text) ─▶ brain ─▶ confirmations (quote checked by quote_is_real)
         TwiML: <Say> reply + <Gather> again   ...or <Say> goodbye + <Hangup/>
    POST /api/twilio/status/{call_id}  ◀──────── CallStatus: completed | no-answer | busy | failed | canceled
      └─ end_call(), or a NO_ANSWER on a system turn (task RETRY, attempts + 1)

Every webhook must carry a valid X-Twilio-Signature (HMAC-SHA1 of URL + sorted POST params, keyed with
the auth token), else 403. Live calls are kept in memory (service.LIVE + PHONE below): a server restart
in the middle of a call drops it, and Twilio then hears a polite goodbye.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
from dataclasses import dataclass
from xml.sax.saxutils import escape

import httpx

from app import config
from app.api import service
from app.calls.case import broker_name
from app.followup.models import CallTurn, Confirmation, ConfirmationType, FollowUpTask
from app.store import Store

log = logging.getLogger(__name__)

API_BASE = "https://api.twilio.com/2010-04-01"
TIMEOUT_S = 10.0
TRANSPORT: httpx.BaseTransport | None = None  # tests put an httpx.MockTransport here: no real network
MAX_SILENCES = 2  # this many empty <Gather>s in a row and we say goodbye
DEFAULT_DISCLOSURE = ("This is an automated assistant calling for {broker} about load {load_id}. "
                      "This call is not recorded.")
NOT_ANSWERED = {"no-answer", "busy", "failed", "canceled"}  # Twilio's final CallStatus values without a talk
SORRY = "Sorry, this call can't continue right now. A person from our team will call you back. Goodbye."


class PhoneNotConfigured(Exception):
    """A TWILIO_* key or CONTINUITY_PUBLIC_URL (https) is missing. The API answers 503."""


class PhoneError(Exception):
    """Twilio refused the call or was not reachable. The message is safe to show. The API answers 502."""


class BadNumber(ValueError):
    """The contact number can't be dialled (not US, not valid, or a demo number). The API answers 400."""


def _cfg(key: str) -> str:
    """One setting from .env (tests replace this function)."""
    return config.get(key)


# ---------- config ----------


def public_url() -> str:
    return _cfg("CONTINUITY_PUBLIC_URL").rstrip("/")


def phone_ready() -> bool:
    """All four settings present and the public URL is https (Twilio must reach us). Never raises."""
    keys = ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER")
    return all(_cfg(k) for k in keys) and public_url().startswith("https://")


def require_ready() -> None:
    if not phone_ready():
        raise PhoneNotConfigured("phone not configured: set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, "
                                 "TWILIO_FROM_NUMBER and an https CONTINUITY_PUBLIC_URL in .env (docs/PHONE.md)")


def disclosure(task: FollowUpTask) -> str:
    """The first sentence of every phone call. PHONE_DISCLOSURE in .env changes it ("off" = none)."""
    template = _cfg("PHONE_DISCLOSURE") or DEFAULT_DISCLOSURE
    if template.strip().lower() == "off":
        return ""
    return template.replace("{broker}", broker_name(task)).replace("{load_id}", task.load_id)


# ---------- phone numbers ----------


def is_demo_number(e164: str) -> bool:
    """The demo's made-up numbers: area code 555 ("(555) 010-4477"), or the reserved 555-0100..0199 lines."""
    digits = e164[2:]  # drop "+1"
    return digits[:3] == "555" or (digits[3:6] == "555" and digits[6:8] == "01")


def to_e164(raw: str | None) -> str:
    """'(312) 555-2368' -> '+13125552368'. US (+1) only. Raises BadNumber with a clear reason.

    Demo numbers are refused here too, so nobody dials the fictional numbers on the sample loads."""
    if not raw or not raw.strip():
        raise BadNumber("no phone number for this contact")
    s = re.sub(r"[\s().\-]", "", raw.strip())
    if s.startswith("+") and not s.startswith("+1"):
        raise BadNumber(f"only US numbers (+1) can be called, not {raw!r}")
    digits = s.lstrip("+")
    if not digits.isdigit():
        raise BadNumber(f"not a phone number: {raw!r}")
    if len(digits) == 11 and digits[0] == "1":
        digits = digits[1:]
    if len(digits) != 10:
        raise BadNumber(f"not a 10-digit US number: {raw!r}")
    e164 = "+1" + digits
    if is_demo_number(e164):
        raise BadNumber(f"demo number, not dialable: {raw}")
    if digits[0] in "01" or digits[3] in "01":  # US area codes and exchanges start with 2-9
        raise BadNumber(f"not a valid US number: {raw!r}")
    return e164


# ---------- Twilio's request signature ----------


def signature(auth_token: str, url: str, params: list[tuple[str, str]]) -> str:
    """Twilio's X-Twilio-Signature: base64(HMAC-SHA1(token, url + key1 + value1 + key2 + value2 ...)),
    with the POST params sorted by key."""
    data = url + "".join(k + v for k, v in sorted(params))
    digest = hmac.new(auth_token.encode(), data.encode(), hashlib.sha1).digest()
    return base64.b64encode(digest).decode()


def signature_ok(auth_token: str, url: str, params: list[tuple[str, str]], given: str | None) -> bool:
    if not auth_token or not given:
        return False
    return hmac.compare_digest(signature(auth_token, url, params).encode(), given.encode())


# ---------- TwiML (the XML Twilio reads to know what to do) ----------


def _attr(value: str) -> str:
    return escape(value, {'"': "&quot;"})


def _say(text: str) -> str:
    voice = _cfg("TWILIO_VOICE")
    v = f' voice="{_attr(voice)}"' if voice else ""
    return f'<Say{v} language="en-US">{escape(text)}</Say>' if text else ""


def _doc(body: str) -> str:
    return f'<?xml version="1.0" encoding="UTF-8"?><Response>{body}</Response>'


def gather_url(call_id: str) -> str:
    return f"{public_url()}/api/twilio/gather/{call_id}"


def twiml_say_gather(texts: list[str], call_id: str) -> str:
    """Say the lines, then listen. No speech → Twilio still posts to the action (actionOnEmptyResult)."""
    url = _attr(gather_url(call_id))
    says = "".join(_say(t) for t in texts)
    return _doc(f'{says}<Gather input="speech" action="{url}" method="POST" speechTimeout="auto" '
                f'language="en-US" actionOnEmptyResult="true"/><Redirect method="POST">{url}</Redirect>')


def twiml_hangup(texts: list[str]) -> str:
    return _doc("".join(_say(t) for t in texts) + "<Hangup/>")


# ---------- the REST call that makes the phone ring ----------


def place_call(task: FollowUpTask, to_number: str, call_id: str) -> str:
    """Ask Twilio to dial to_number (E.164). Twilio then fetches our TwiML. Returns Twilio's call SID."""
    require_ready()
    sid, token, base = _cfg("TWILIO_ACCOUNT_SID"), _cfg("TWILIO_AUTH_TOKEN"), public_url()
    form = {
        "To": to_number,
        "From": _cfg("TWILIO_FROM_NUMBER"),
        "Url": f"{base}/api/twilio/voice/{call_id}",
        "Method": "POST",
        "StatusCallback": f"{base}/api/twilio/status/{call_id}",
        "StatusCallbackMethod": "POST",
        "StatusCallbackEvent": ["answered", "completed"],  # sent as two fields with the same name
        "Record": "false",
    }
    try:
        with httpx.Client(timeout=TIMEOUT_S, transport=TRANSPORT, auth=(sid, token)) as http:
            res = http.post(f"{API_BASE}/Accounts/{sid}/Calls.json", data=form)
    except httpx.HTTPError as e:
        raise PhoneError(f"Twilio is not reachable ({type(e).__name__})") from e
    if res.status_code >= 400:
        try:
            why = str(res.json().get("message", ""))[:200]
        except ValueError:
            why = res.text[:200]
        raise PhoneError(f"Twilio refused the call ({res.status_code}): {why}")
    try:
        return str(res.json()["sid"])
    except (ValueError, KeyError, TypeError) as e:
        raise PhoneError("Twilio answered without a call sid") from e


# ---------- the live phone calls (in memory, next to service.LIVE) ----------


@dataclass
class PhoneCall:
    call_id: str
    task_id: str
    to: str
    twilio_sid: str = ""
    answered: bool = False  # Twilio fetched the voice TwiML, so someone (or a voicemail) picked up
    silences: int = 0


PHONE: dict[str, PhoneCall] = {}  # call id -> phone details (in memory only, like service.LIVE)


def start_phone_call(store: Store, task_id: str, brain: str = "auto") -> dict:
    """Check config + number, open a call session, ask Twilio to dial. Raises PhoneNotConfigured,
    KeyError (no task), BadNumber, PhoneError. Nothing is dialled unless every check passes."""
    require_ready()
    found = store.find_task(task_id)
    if found is None:
        raise KeyError(task_id)
    _, task = found
    to = to_e164(task.contact.phone if task.contact else None)
    record, _ = service.start_call(store, task_id, mode="phone", brain=brain)
    PHONE[record.id] = PhoneCall(call_id=record.id, task_id=task_id, to=to)
    try:
        sid = place_call(task, to, record.id)
    except Exception:
        PHONE.pop(record.id, None)
        service.end_call(store, record.id)  # task goes to RETRY, like any call without an outcome
        raise
    PHONE[record.id].twilio_sid = sid
    state = store.get(record.load_id)
    state.log("user", "phone_call_placed", call_id=record.id, task_id=task_id, twilio_sid=sid)
    store.save(state)
    return {"call": record.model_dump(mode="json"), "twilio_sid": sid}


def _session(call_id: str):
    live = service.LIVE.get(call_id)
    return live.session if live else None


def on_answer(store: Store, call_id: str) -> str:
    """Twilio's first webhook: they picked up. Say the disclosure + the opening line, then listen."""
    session, phone = _session(call_id), PHONE.get(call_id)
    if session is None or phone is None:
        return twiml_hangup([SORRY])
    texts = [t.text for t in session.record.turns if t.speaker == "agent"][:1]  # the opening line
    if not phone.answered:
        phone.answered = True
        line = disclosure(session.task)
        if line:  # the disclosure goes into the transcript too, as the first agent turn
            session.record.turns.insert(0, CallTurn(speaker="agent", text=line))
            texts.insert(0, line)
        live, state, _ = service._live(store, call_id)
        service._save_call(state, session.record)
        state.log("agent", "phone_answered", call_id=call_id, task_id=live.task_id)
        store.save(state)
    else:  # Twilio fetched the TwiML again (a retry): repeat what we said
        texts = [t.text for t in session.record.turns if t.speaker == "agent"][:2]
    return twiml_say_gather(texts, call_id)


def on_speech(store: Store, call_id: str, speech: str) -> str:
    """One <Gather> came back. Their words go to the brain exactly like a typed turn."""
    phone = PHONE.get(call_id)
    if call_id not in service.LIVE or phone is None:
        return twiml_hangup([SORRY])
    speech = speech.strip()
    if not speech:
        phone.silences += 1
        if phone.silences >= MAX_SILENCES:
            service.end_call(store, call_id)  # no outcome → task RETRY
            PHONE.pop(call_id, None)
            return twiml_hangup(["I can't hear you, so I'll call back later. Goodbye."])
        return twiml_say_gather(["Sorry, I didn't hear you. Are you still there?"], call_id)
    phone.silences = 0
    out = service.call_turn(store, call_id, speech)
    if out["done"]:
        PHONE.pop(call_id, None)
        return twiml_hangup([out["agent_text"]])
    return twiml_say_gather([out["agent_text"]], call_id)


def on_status(store: Store, call_id: str, status: str) -> None:
    """Twilio's status callback. Only final statuses matter; a call that is already over changes nothing."""
    status = status.strip().lower()
    phone = PHONE.get(call_id)
    if call_id not in service.LIVE:
        PHONE.pop(call_id, None)
        return
    if status in NOT_ANSWERED or (status == "completed" and phone is not None and not phone.answered):
        _no_answer(store, call_id, status)
    elif status == "completed":  # they hung up mid-call
        service.end_call(store, call_id)
    else:
        return  # "answered", "ringing", ... : nothing to do yet
    PHONE.pop(call_id, None)


def _no_answer(store: Store, call_id: str, status: str) -> None:
    """Nobody talked: a SYSTEM turn and a NO_ANSWER quoting it (the same rule as session.no_answer())."""
    live, state, task = service._live(store, call_id)
    session = live.session
    record = session.record
    record.turns = [t for t in record.turns if t.speaker != "agent"]  # the opening line was never heard
    text = f"[no answer: phone status {status}]"
    record.turns.append(CallTurn(speaker="system", text=text))
    c = Confirmation(type=ConfirmationType.NO_ANSWER, value={"twilio_status": status}, quote=text,
                     turn_index=len(record.turns) - 1, call_id=record.id, by="system")
    record.confirmations.append(c)
    session.end()
    service._save_call(state, record)
    service._apply_all(state, task, record, [c])
    service._finish(state, task, record)
    service.LIVE.pop(call_id, None)
    store.save(state)
