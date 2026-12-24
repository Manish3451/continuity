# 2-minute demo (to screen-record yourself)

Everything here is free: synthetic data, local OCR, the keyword call agent, no LLM.
The screenshots in `docs/screens/` were taken by following these steps (1440x900).

## Before you record

```bash
cd frontend && npm install && npm run build
cd ../backend && uv run uvicorn app.main:app --port 8000
```

Open http://localhost:8000/app/ (the bare http://localhost:8000 is the marketing site). Make sure the top of your `.env` does **not** say `CALL_BRAIN=llm`,
`EXTRACT_MODE=rules+llm` or `VLM_ENABLED=1`. Reset the data so every load starts open:

```bash
curl -X POST http://localhost:8000/api/demo/reset
```

Zoom the browser to 100%. Close other tabs. Record at 1440x900 if you can.

## The script

| time | click | say |
|---|---|---|
| 0:00 | Loads page `#/` | "This is Continuity, a back-office desk for small freight brokers. Five sample loads, all made up. Four have money held, one is ready to bill." ![](screens/01-loads.png) |
| 0:15 | LD-1045, then the **Line items** tab | "Each load becomes line items: what we bill the customer and what we pay the carrier. The lumper is $325, but the rate con caps it at $200, so that one line is held. The linehaul can still be billed." ![](screens/02-ld1045-line-items.png) |
| 0:35 | the quote on the right | "Every number points back to the exact line in the paper it came from. The rules decide. The AI only reads." |
| 0:45 | LD-1042, **Overview** | "LD-1042 has two problems: damage noted on the POD, and detention overclaimed. The carrier billed $350, the rate con allows $300." ![](screens/03-ld1042-overview.png) |
| 0:55 | **Documents** tab | "Here are the papers it read, with the fields it took from each line." ![](screens/04-ld1042-documents.png) |
| 1:05 | **Follow-ups** tab | "Each problem a carrier can fix becomes a follow-up task." ![](screens/05-ld1042-followups.png) |
| 1:10 | the detention task, **Email** | "It can write a chase email. It only uses facts and quotes from the papers. It does not send it: a person checks and sends." ![](screens/06-ld1042-email-draft.png) |
| 1:20 | **Call**, Simulate, Cooperative, **Run simulated call** | "Or it can call. This is a simulated dispatcher. The agent says it is automated, explains the numbers, and asks for $300." ![](screens/07-call-simulated.png) |
| 1:35 | the confirmation card | "The dispatcher says 'Yeah, $300 is fine.' That becomes a confirmation, and it must quote their exact words. The detention problem is now resolved, and the rules ran again." |
| 1:45 | **Audit packet** tab | "Finally the audit packet: the money, each problem, how it was closed, the call, and every event. One PDF for an auditor or a customer dispute." ![](screens/08-ld1042-audit-packet.png) |
| 1:55 | Follow-ups `#/followups` | "That's the loop: read, check, hold, chase, confirm, prove." ![](screens/09-all-followups.png) |

## Do not click during the demo

- **Call with Earshot**: it opens another app (Earshot), which must be running on its own port (see docs/EARSHOT_HANDOFF.md).
- **Call by phone**: it is disabled until you set up a Twilio number. Leave it.
- **Talk**: browser voice. It works, but it needs a microphone and takes longer than 2 minutes.

## After recording

Reset the data again (`curl -X POST .../api/demo/reset`) so the next viewer starts clean.

A silent version of these steps is in `screens/demo.gif` (made from the screenshots with ffmpeg).
