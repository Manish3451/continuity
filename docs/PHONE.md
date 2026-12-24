# Phone calls through Twilio (Sprint E1)

Status: built and tested against a **fake** Twilio only. No real call has been made yet: there is no
Twilio number. Code: `backend/app/integrations/twilio_voice.py` (the logic) and
`backend/app/api/twilio_routes.py` (the HTTP routes). Tests: `backend/tests/test_twilio.py`.

## The idea in one sentence

Twilio is a company that owns real phone lines. We ask it, over the internet, "please ring this number",
and every time the carrier says something, Twilio asks our server "what should I say next?".
Our server answers with the **same call brain** the typed calls use, so the rules are the same: every
confirmation must quote the carrier's exact words.

## How one call flows

```
 Continuity (our server)            Twilio                         carrier's phone
 ───────────────────────            ──────                         ───────────────
 you click "Call by phone"
 POST /api/tasks/{id}/phone
   checks: keys set? US number? not a demo number?
   opens a call session (same brain as a typed call)
   POST .../Accounts/{SID}/Calls.json ──▶ "ring +1312..."
                                        dials ───────────────────▶ ring ring
                                                                    "Hello?" (they pick up)
 POST /api/twilio/voice/{call_id} ◀──── "they answered, what do I say?"
   TwiML: <Say> disclosure + opening line
          <Gather input="speech">  ───▶ speaks, then listens ─────▶ hears the agent
                                                                    "Okay fine, $300 works."
 POST /api/twilio/gather/{call_id} ◀─── SpeechResult="Okay fine, $300 works."
   call_turn(text) ─▶ brain ─▶ DETENTION_ACCEPTED, quote checked
   TwiML: <Say> "Thank you... Goodbye." <Hangup/>  ──▶ speaks, hangs up
 POST /api/twilio/status/{call_id} ◀─── CallStatus=completed (or no-answer, busy, failed)
   nothing left to do (or: NO_ANSWER, task goes to RETRY)

 meanwhile the browser polls GET /api/loads/{id} every 2 s and shows the transcript as it fills
```

**TwiML** is a tiny XML language Twilio reads. Example of what we send back:

```xml
<Response>
  <Say language="en-US">This is an automated assistant calling for ... This call is not recorded.</Say>
  <Say language="en-US">Hi Chris, this is an automated billing assistant ... Can you confirm $300?</Say>
  <Gather input="speech" action="https://YOUR-URL/api/twilio/gather/call_ab12cd34" speechTimeout="auto"
          language="en-US" actionOnEmptyResult="true"/>
</Response>
```

All text is XML-escaped (`&` becomes `&amp;`), so a carrier name like "Tom & Jerry" cannot break the XML.

## Safety built in

| Check | What happens |
|---|---|
| Twilio keys missing, or `CONTINUITY_PUBLIC_URL` is not `https://` | 503 "phone not configured"; the button stays disabled |
| Number is not US (+1), or not a valid 10-digit number | 400, nothing is dialled |
| Number is a demo number: area code 555 (the sample loads use `(555) 010-xxxx`) or 555-0100..0199 | 400 "demo number, not dialable" |
| A request to `/api/twilio/*` without a valid `X-Twilio-Signature` | 403. Anyone on the internet can reach a public URL, so we check that the request really came from Twilio |
| They don't answer, the line is busy, or the call fails | a system turn `[no answer: phone status busy]` + NO_ANSWER; the task goes to RETRY, attempts + 1 |
| Silence twice in a row | the agent says goodbye and hangs up; the task goes to RETRY |
| They hang up in the middle | the call is ended; no outcome means the task goes to RETRY |
| `Record=false` on every call | Twilio is asked not to record |

**The signature check, simply:** Twilio takes the full URL it called, adds every form field (sorted by
name, name then value), and makes an HMAC-SHA1 of that text using your auth token as the key. Only
Twilio and you know the token, so only Twilio can make a matching signature. We do the same sum and
compare. The test `test_signature_matches_twilios_documented_example` checks our sum against the
example in Twilio's own docs.

## Disclosure and the law (please read)

Every phone call starts with a disclosure sentence. The default is:

> This is an automated assistant calling for {broker} about load {load_id}. This call is not recorded.

Change it with `PHONE_DISCLOSURE` in `.env` (`{broker}` and `{load_id}` are filled in; `off` removes it,
though the opening line still says "automated billing assistant").

Laws about calling people with an automated or AI voice, and about recording calls, **are different
from state to state in the US**, and there are federal rules too (for example around automated calls
and consent). This is not legal advice: before calling real carriers, check the rules that apply to you
and to the states you call, or ask a lawyer. Calls are not recorded by Twilio here, but our server does
keep a written transcript of what Twilio heard, so say so in the disclosure if your rules need it.

## What you need to do to make a real call

1. Make a Twilio account. Set a spending limit / low balance alerts in the Twilio console first.
2. Buy one US phone number with Voice in the console. (A trial account can usually only call numbers you
   have verified; that is fine for testing with your own phone.)
3. Put these in the project's `.env` (never in code or git):
   ```
   TWILIO_ACCOUNT_SID=AC...        # from the Twilio console
   TWILIO_AUTH_TOKEN=...           # from the Twilio console; this is a secret
   TWILIO_FROM_NUMBER=+1XXXXXXXXXX # the number you bought, in +1 format
   CONTINUITY_PUBLIC_URL=https://YOUR-NAME.ngrok-free.app   # must be public https
   ```
   `CONTINUITY_PUBLIC_URL` is also used by the Earshot handoff. Twilio's servers must reach it, so
   `http://localhost:8010` will not work for phone calls.
4. For testing on your laptop, run the backend and open a tunnel with **ngrok**:
   `ngrok http 8010` gives you an https URL; put it in `CONTINUITY_PUBLIC_URL` and restart the backend.
5. Open a load whose contact has a real number you own (the demo loads have fake 555 numbers on purpose),
   open the call panel, press **Call by phone**. Answer your phone and play the dispatcher.

**Cost:** you pay Twilio for the phone number every month and for every minute of every call, plus speech
recognition on `<Gather>`. Prices change and depend on the country and features, so check Twilio's
current pricing page before you start. With the free keyword brain, Continuity itself costs nothing extra;
with `CALL_BRAIN=llm` each turn is also an LLM call.

## Limits of this first version

- **Turn-taking is slow-ish.** `<Gather speechTimeout="auto">` waits for a pause before it sends the words,
  then Twilio speaks our reply. Expect a noticeable gap after each sentence. You can't interrupt the agent.
- **Twilio's ears and voice, not Earshot's.** Speech recognition is Twilio's built-in one, and the voice is
  Twilio's `<Say>` voice (`TWILIO_VOICE` in `.env` picks another one; some voices cost more). It will sound
  more robotic than Earshot, and it may mishear numbers. The brain repeats numbers back before recording.
- **Live calls live in memory.** The running session (`service.LIVE`) and the Twilio details
  (`twilio_voice.PHONE`) are in memory only. If the server restarts mid-call, Twilio's next request gets
  a polite "a person will call you back" and a hang-up, and the task stays as it was.
- **Voicemail counts as answered.** If a voicemail picks up, the agent talks to it, hears nothing, and
  hangs up after two silences (task RETRY). Twilio's answering-machine detection is not switched on.
- **No hang-up button for phone calls yet.** The call ends when the agent finishes, after two silences,
  or when the carrier hangs up.
- **One process only.** Two backend workers would not share the in-memory calls.

## Next step (not built): Earshot's own voice over the phone

Your goal is for the phone call to sound like Earshot, with your own speech recognition, voice and fast
turn-taking. Twilio supports that with **Media Streams**: instead of `<Gather>`, the TwiML says
`<Connect><Stream url="wss://.../media"/></Connect>` and Twilio sends the raw call audio (8 kHz mu-law, in
small chunks over a websocket) to your server and plays back the audio you send.

```
 carrier's phone ◀──audio──▶ Twilio ◀──websocket, mu-law 8 kHz──▶ Earshot (speech-to-text, brain, voice)
                                                                     │ confirmations (quote + type)
                                                                     ▼
                                              Continuity POST /api/integrations/earshot/events
                                              (the same quote check as today, docs/EARSHOT_HANDOFF.md)
```

So Continuity would still place the call (the REST part in this file stays), but the voice webhook would
answer with `<Connect><Stream>` pointing at Earshot, and Earshot would send results back through the
existing handoff events. The hard parts are audio format conversion, barge-in (stopping the agent's
voice when the carrier talks) and latency.
