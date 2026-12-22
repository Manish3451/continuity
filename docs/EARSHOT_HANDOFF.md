# Continuity → Earshot call handoff (contract, 2026-12-19)

The user clicks **Call with Earshot** on a follow-up task in Continuity. Earshot (the user's voice-agent app) runs the call with its own voice and agent loop; the user plays the carrier's dispatcher. Every confirmation and the end of the call flow back to Continuity, which resolves the exception.

```
Continuity (:8010)                                Earshot (:8000, branch continuity-handoff)
POST /api/tasks/{task_id}/earshot
  └─ POST {EARSHOT_URL}/api/handoff/jobs  ───────▶ store job → {job_id, url}
  ◀─ {job_id, url}                                  url = {EARSHOT public origin}/?job={job_id}#live call
browser opens url in a new tab ─────────────────▶ page reads ?job=, fetches GET /api/handoff/jobs/{job_id},
                                                    pre-selects case "freight_followup" + the job, voice us_female
                                                    user presses Start → text call (/ws/rescue) or live call (duplex)
                                                    agent tools: record_confirmation / schedule_callback / escalate
POST /api/integrations/earshot/events ◀──────────  on every confirmation AND when the call ends
  validate quote → apply_confirmation → audit
UI polls the load and shows transcript + result
```

## Config (both `.env` files already contain these; never print them)
- Continuity: `EARSHOT_URL=http://localhost:8000`, `HANDOFF_SECRET=…`, `CONTINUITY_PUBLIC_URL=http://localhost:8010`
- Earshot: `HANDOFF_SECRET=…` (same value), `CONTINUITY_URL=http://localhost:8010`
- Both sides send/check header `X-Handoff-Secret: <HANDOFF_SECRET>` on server-to-server calls. Missing/wrong → 401. If `HANDOFF_SECRET` is unset, the endpoints return 503 "handoff not configured".

## 1. Create a job: Continuity → Earshot
`POST {EARSHOT_URL}/api/handoff/jobs`, header `X-Handoff-Secret`, JSON:
```json
{
  "job_id": "J3f9a1c2b7e4d",            // "J" + 12 hex chars (fits Earshot's 20-char record id)
  "task_id": "LD-1042:DETENTION_OVERCLAIMED",
  "load_id": "LD-1042",
  "exception_code": "DETENTION_OVERCLAIMED",
  "broker": "Sample Freight Brokerage LLC",
  "contact": {"name": "Chris Malone", "company": "Prairie Line Carriers LLC", "phone": "(555) 010-4477", "email": "..."},
  "ask": "Ask them to accept $300 detention or send proof of the extra time.",
  "facts": {"load_id": "LD-1042", "claimed": 350.0, "allowed": 300.0, "hours_at_receiver": 6, "free_hours": 2, "rate": 75.0},
  "allowed": ["DETENTION_ACCEPTED", "DETENTION_DISPUTED", "NO_ANSWER", "CALLBACK", "WRONG_CONTACT", "ESCALATE"],
  "opening": "Hi Chris, this is an automated billing assistant for Sample Freight Brokerage LLC, calling about load LD-1042. ...",
  "callback_url": "http://localhost:8010/api/integrations/earshot/events"
}
```
Response `200`: `{"job_id": "...", "url": "http://localhost:8000/?job=J3f9a1c2b7e4d#live%20call"}`.
Continuity builds `opening` with `app.calls.case` (the same disclosure line as its own agent).

`GET /api/handoff/jobs/{job_id}` (no secret; used by Earshot's own page) → the job JSON **without** `callback_url`, plus `"status": "waiting"|"in_call"|"ended"` and `"confirmations": [...]`.

## 2. The call inside Earshot
- New case `freight_followup` (kind `"freight"`): its record is the job (not the mock DMS). Start message on either socket: `{"type":"start","awb":"<job_id>","case":"freight_followup","voice":"us_female"}`.
- Language: US English. The agent speaks the job's `opening` first (code, not the model, so the AI disclosure is word for word).
- Prompt: purpose from `exception_code` + `ask`; may cite only `facts`; 1–2 short sentences; confirm numbers back; never agree above `facts.allowed`; never promise payment dates; never invent a confirmation; escalate on anger / confusion.
- Tools (freight case only): `record_confirmation(type, value, quote)`, `schedule_callback(when, quote)`, `escalate(reason)`, plus Earshot's normal end-of-call mechanism. Validation (return `{"ok": false, "error": ...}`, never raise): type ∈ `allowed`; `quote` must appear (case/space-insensitive) in one of the **customer's** turns; `DETENTION_ACCEPTED.value.amount` ≤ `facts.allowed`.
- Earshot's keyword brain (no key) must still handle the freight case at a basic level (accept "$300 fine" → DETENTION_ACCEPTED, "send it tomorrow" → POD_WILL_SEND, "call me back" → CALLBACK), like its other cases.

## 3. Events: Earshot → Continuity
`POST {callback_url}`, header `X-Handoff-Secret`, JSON:
```json
{
  "job_id": "J3f9a1c2b7e4d",
  "task_id": "LD-1042:DETENTION_OVERCLAIMED",
  "load_id": "LD-1042",
  "event": "confirmation",               // or "ended"
  "confirmation": {"type": "DETENTION_ACCEPTED", "value": {"amount": 300}, "quote": "Yeah, $300 is fine"},  // only for "confirmation"
  "call": {
    "mode": "earshot:live",              // or "earshot:text"
    "brain": "llm:anthropic/claude-haiku-5.5",
    "voice": "us_female",
    "turns": [{"speaker": "agent", "text": "..."}, {"speaker": "party", "text": "..."}],
    "started_at": "2026-12-19T17:02:11", "ended_at": null
  }
}
```
- Send on every accepted confirmation (fire-and-forget with a short timeout + 2 retries; a failure is logged, never breaks the call) and once with `"event": "ended"` when the call finishes or the socket closes.
- Continuity is the source of truth: it re-checks every quote against the party turns in `call.turns`, the type against the task's allowed list, then applies it with `apply_confirmation`. Duplicate events are idempotent (same job + type + quote = applied once).

## 4. Continuity side
- `POST /api/tasks/{task_id}/earshot` → `{"job_id", "url"}`; 502 with a readable message if Earshot isn't reachable.
- `POST /api/integrations/earshot/events` → `{"ok": true}`; the CallRecord id is `"earshot-<job_id>"`, mode from the event, stored with the load's calls; audit actor `"earshot"` for the call and `"carrier:<name>"` for confirmations.
- `GET /api/health` gains `"earshot": true|false` (reachable, 1 s timeout).
- UI: the call drawer gets a primary **Call with Earshot** action (shown when health.earshot is true): opens the url in a new tab, then shows "Waiting for the Earshot call…" and polls the load every 2 s, rendering the transcript and confirmation cards as events arrive.

## Rules for builders
No real paid calls (fake HTTP in tests), never read or print `.env`, no new dependencies, no commits or pushes. Earshot work happens on branch `continuity-handoff` only.

---

# Part 2: Earshot embedded headless in Continuity's own UI (2026-12-19)

The user wants the call to run INSIDE Continuity's call drawer with Continuity's look. Earshot provides the voice + agent only. No new tab, no Earshot UI, no Earshot login.

```
Continuity browser ── createEarshotCall(...) ──WebSocket──▶ Earshot (:8000)  /ws/duplex (live) or /ws/rescue (text)
        ▲  events (turns, confirmations, audio state)            │ webhook (Part 1, unchanged) ─▶ Continuity server
        └─ Continuity renders everything with its own components ┘
```

## A. Job token (Earshot)
- `POST /api/handoff/jobs` response gains `"token"`: `"{job_id}.{expires_unix}.{hmac_sha256_hex(HANDOFF_SECRET, job_id + '.' + expires_unix)}"`, valid 2 hours.
- Earshot's gate accepts this token (as `?code=<token>` on WebSockets, `Authorization: Bearer <token>` on fetch) **only** for: `/ws/rescue`, `/ws/duplex`, Earshot's speech endpoints the call needs (e.g. `/api/rescue/speech`, `/api/rescue/stt`), and `GET /api/handoff/jobs/{job_id}` — and on the sockets only for a start message whose `awb` equals the token's job id with `case: "freight_followup"`. Expired / wrong job / bad signature → refused (401 / socket closed 1008). Supabase login and access codes keep working as before for everything else. The token user counts against limits as a "handoff" user (don't crash code that expects ws.state.user; use a small stand-in user object if needed).
- CORS + WebSocket origin: allow `CONTINUITY_URL`'s origin and `http://localhost:5173`.

## B. Headless client library (Earshot owns it)
File `frontend/src/sdk/earshotCall.ts` in Earshot (framework-free TypeScript; may import Earshot's existing audio helpers by copying them into `frontend/src/sdk/`), and an identical **vendored copy** written by the Earshot builder into Continuity at `frontend/src/earshot/` (`index.ts` exports the API below; other files are its helpers). Continuity must only import from `frontend/src/earshot/index.ts`.

```ts
export type EarshotMode = "live" | "text";
export type EarshotStatus = "connecting" | "in_call" | "ended" | "error";
export type EarshotAudio = "idle" | "listening" | "user_speaking" | "thinking" | "agent_speaking";
export type EarshotEvent =
  | { type: "status"; status: EarshotStatus; message?: string }
  | { type: "turn"; speaker: "agent" | "party"; text: string; final: boolean }   // non-final = live partial transcript
  | { type: "confirmation"; confirmation: { type: string; value: Record<string, unknown>; quote: string } }
  | { type: "audio"; state: EarshotAudio }
  | { type: "level"; value: number };                                             // mic level 0..1 (live mode), optional
export interface EarshotCallOptions {
  baseUrl: string;            // e.g. "http://localhost:8000"
  jobId: string;
  token: string;
  mode: EarshotMode;          // "live": duplex mic audio + Earshot voice (GPU speech); "text": typed/STT text in, agent text out
  voice?: "us_female" | "us_male";       // default us_female
  speakReplies?: boolean;     // text mode: speak agent replies with Earshot's voice if its speech endpoint works, else browser speechSynthesis (default true)
  onEvent: (e: EarshotEvent) => void;
}
export interface EarshotCall {
  start(): Promise<void>;     // opens the socket, sends start; live mode asks for the mic
  say(text: string): void;    // text mode: what the carrier said
  mute(muted: boolean): void; // live mode
  hangUp(): void;             // ends the call (Earshot then sends the "ended" webhook)
}
export function createEarshotCall(opts: EarshotCallOptions): EarshotCall;
```

## C. Continuity
- `POST /api/tasks/{task_id}/earshot` response becomes `{"job_id", "url", "token", "earshot_url"}` (`earshot_url` = `EARSHOT_URL`, the base the browser connects to).
- The call drawer's "Call with Earshot" runs the call **in the drawer** with `createEarshotCall`, mode switch Live / Text (default Live), rendered with Continuity's existing transcript, confirmation-card and mic-state components (Hallmark light design). On a `confirmation` event, refresh the load (the webhook is still the source of truth). Remove the "open new tab" flow (keep the url as a small "open in Earshot" fallback link only).
