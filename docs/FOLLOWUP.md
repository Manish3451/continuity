# Chase & confirm: from an exception to a resolved load

The product is one loop, not extraction alone:

```
 documents ─▶ EXTRACT ─▶ QUOTE (evidence) ─▶ exception ─▶ VOICE CALL ─▶ CONFIRMATION ─▶ resolved
 (built)       (built)    (built)              (built)      Earshot        typed + quoted    → ready to bill
                                                                          from the call
```

Example, load LD-1042:
1. The rules find `DETENTION_OVERCLAIMED`: $350 claimed, the rate con allows $300 (evidence: the POD's "Time in 08:00 / Time out 14:00" lines).
2. A follow-up task is created: call Prairie Line's dispatcher, ask them to accept $300 or send proof of the extra time.
3. The agent calls: *"Hi, this is the billing assistant for Sample Freight about load LD-1042. Your detention invoice says $350, but the POD shows 6 hours at the receiver, which is 4 billable hours at $75, so $300. Can you confirm $300?"*
4. The dispatcher says "Yeah, $300 is fine."
5. The agent records a **confirmation**: `DETENTION_ACCEPTED, amount 300`, with the dispatcher's exact words as the quote.
6. The exception resolves itself: carrier pay = $300, and the load is closer to ready to bill.

## Confirmation types

Each confirmation is typed, carries a value, and carries **the quote from the call transcript** (the same rule as extraction: no proof, no update).

| exception | who we call | confirmation types | what happens next |
|---|---|---|---|
| POD_MISSING / POD_UNSIGNED | carrier dispatcher or driver | `POD_WILL_SEND` (by when, to where) · `POD_SENT` · `POD_UNAVAILABLE` (reason) | wait for the document, re-run the pipeline when it arrives; chase again after the deadline |
| DETENTION_OVERCLAIMED | carrier | `DETENTION_ACCEPTED` (amount) · `DETENTION_DISPUTED` (claimed hours, will send proof) | accepted → carrier pay set, exception resolved; disputed → wait for proof, then a human decides |
| DETENTION_NO_EVIDENCE | carrier | `TIMES_CONFIRMED` (in/out times + who signed) · `WILL_SEND_SIGNED_TIMES` | times recorded as evidence (marked "from call"), a human approves |
| LUMPER (no receipt / over cap) | carrier or driver | `RECEIPT_WILL_SEND` · `AMOUNT_CORRECTED` (amount) | wait for receipt / update amount |
| OSD_NOTED (damage) | carrier, sometimes the receiver | `DAMAGE_DETAILS` (pieces, refused or accepted, photos?) | always goes to a human: claim or deduction is a business decision |
| any | | `NO_ANSWER` · `CALLBACK` (when) · `WRONG_CONTACT` · `ESCALATE` | retry later, update the contact, or hand over to a person |

**What the agent must never do:** agree to a new amount the rules don't allow, promise payment dates, or record a confirmation the other person didn't actually give. Money changes above the rate con always go to a human.

## Where Earshot fits

Earshot already has what this needs, built for delivery-rescue calls: a call **case** (purpose, steps, allowed tools), a **tool-using agent loop** (think → tools → speak), an LLM brain plus a free keyword baseline, **simulated people** to test on (scripted and LLM personas), duplex voice, and Indian voices. What it doesn't have yet: phone lines (Twilio) and a native US-English voice.

Plan: Continuity owns the follow-up logic (tasks, the freight case, tools, confirmations). Earshot's agent pattern is reused for the call, and Earshot's voice is the speech layer on top.

## Build order (stop and explain after each)

| # | what | cost |
|---|---|---|
| C1 ✅ | **Follow-up tasks:** each exception becomes a task (who to call, what to ask, which confirmation types count, deadline). Carrier contact on the rate con. Tasks saved in SQLite. | free |
| C2 ✅ | **Call agent, text mode:** the freight case + tools (`get_load`, `record_confirmation`, `schedule_callback`, `escalate`), Earshot's agent loop, an LLM brain + keyword baseline. Tested against **simulated dispatchers** (scripted, then LLM personas: cooperative, busy, disputes, wrong person). | LLM, cents, needs OK |
| C3 ✅ | **Confirmation → resolution:** confirmations update the load (carrier pay, waiting for a document, human review) and re-run the rules. Audit trail: who confirmed what, quote, time. | free |
| C4 ✅ (free run) | **Eval:** about 10 call scenarios. Score: right confirmation type and value, quote really in the transcript, zero invented confirmations, escalates when it should. | cents |
| C5 ✅ (browser speech) | **Voice in the browser:** plug the agent into Earshot's duplex voice for a live demo call. | Earshot speech server |
| C6 | **Real phone calls:** Twilio outbound and a US-English voice. Compliance first: disclose that it's an AI at the start of the call, record calls only where allowed, and get consent. Business calls to carriers are lower-risk than consumer calls, but the 2024 FCC ruling treats AI voices as "artificial" under the TCPA. | Twilio + speech, needs OK |

Then the web page: loads → exceptions → "call carrier" → transcript + confirmation → resolved → audit packet.

## Later: front office (quote)
Decided 2026-12-19: build the back office first. Later the same pieces (extraction, evidence, voice calls, typed confirmations) move to the front office: customer email → load details → price quote → Earshot calls carriers → rate confirmation.
