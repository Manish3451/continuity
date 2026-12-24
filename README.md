# Continuity AI

**A back-office desk for small US freight brokers.** Drop in a load's documents (rate confirmation, POD, lumper and detention receipts, the TMS export). Continuity reads them, checks them against each other, and shows **ready to bill** or the **exceptions** that block the invoice, each with the exact line of the document that proves it. For an exception it can **call the carrier**, get a confirmation in the carrier's own words, and resolve the load.

Status: **working MVP, all data synthetic** (made-up companies and numbers). Voice calls run in the browser; real phone lines are not connected yet.

![loop](https://img.shields.io/badge/loop-extract_→_evidence_→_call_→_confirm_→_resolve-1f3fbf)

## The loop

```
 documents ─▶ parse ─▶ scope ─▶ extract ─▶ verify ─▶ reconcile ─▶ exception ─▶ call carrier ─▶ confirmation ─▶ resolved
 PDF/scan/    pypdf,   Jev or   rules,     value     8 money      "detention   agent says     "Yeah, $300     exception
 photo/CSV/   RapidOCR keyword  then LLM   must be   rules        $350 vs      the numbers,   is fine"        closes, packet
 Excel/Word   (no Azure)        for gaps   in quote                $300"        asks           (quoted)        records it
```

- **Reading** ([docs/EXTRACTION.md](docs/EXTRACTION.md)): a parser router with fallback (pypdf → RapidOCR, local and free → vision LLM). Azure Document Intelligence and LLMWhisperer slots exist but aren't needed.
- **Evidence:** every extracted value carries its page, line and quote; a value whose quote isn't in the document, or doesn't contain the value, is rejected.
- **Rules** ([backend/app/rules.py](backend/app/rules.py)): deterministic, no AI decides money.
- **Chase & confirm** ([docs/FOLLOWUP.md](docs/FOLLOWUP.md)): each exception becomes a task; the call agent (pattern from the Earshot voice project) says it is an automated assistant, cites only the facts, never agrees above the rate con, and records typed confirmations that must quote the carrier's words.
- **Web app:** loads with money held up, a load page with evidence highlighted in the source document, a call drawer (simulated dispatcher, live voice in the browser, or typing), an audit packet PDF.

## Run it

```bash
cd frontend && npm install && npm run build      # builds the web app into backend/static
cd ../backend && uv sync
uv run uvicorn app.main:app --port 8010          # open http://localhost:8010, click "Load demo data"
uv run pytest                                    # 144 tests, APIs faked, no cost
```

Dev mode for the UI: `cd frontend && npm run dev` (http://localhost:5173, proxies /api to :8000) or `npm run dev:mock` (no backend).

**Paid features are off by default**, even when keys are in `.env`. Switch them on deliberately:

| setting in `.env` | turns on | free default |
|---|---|---|
| `CALL_BRAIN=llm` | the call agent uses the LLM | keyword agent |
| `EXTRACT_MODE=rules+llm` | the LLM fills fields the rules miss on upload | label rules only |
| `VLM_ENABLED=1` | a vision LLM reads poor scans and photos | local OCR only |

## Results (all measured, all synthetic)

| what | result | cost | details |
|---|---|---|---|
| Scope (is it a freight document?) | Jev 6/6, Haiku 5/6, keyword 6/6 on 6 clean files | $0.0007 | [SCOPE_RUN](backend/eval/SCOPE_RUN.md) |
| Extraction, clean PDFs, layout the rules know | rules 22/22, Haiku 22/22 | $0 / $0.001 | [EXTRACT_RUN](backend/eval/EXTRACT_RUN.md) |
| Extraction, same load in unseen wording | rules **0/22**, Haiku **22/22** | $0.001 | same |
| Extraction, tilted scans and a phone photo (local OCR + rules) | 23/25 fields, both planted exceptions found, ~0.7 s per page | $0 | [SCAN_RUN_FREE](backend/eval/SCAN_RUN_FREE.md) |
| Call agent, 12 scenarios (keyword agent vs scripted dispatchers) | 12/12, 0 invented confirmations | $0 | [CALLS_RUN_FREE](backend/eval/CALLS_RUN_FREE.md) |

Honest limits: one synthetic load in a few layouts is a smoke test, not proof. The call-agent 12/12 is inflated by design (the same person wrote the scripts and the keyword rules); the real test is the LLM agent against LLM-played dispatchers, not run yet. No real broker documents yet.

## Not built yet
Real phone calls (Twilio + a US-English voice, with AI disclosure and consent rules first), email intake, TMS integrations, invoicing, login. Later the same loop moves to the front office: quote → carrier calls → rate confirmation.

## Deploy
Docker image, Render blueprint and CI are ready; nothing is deployed yet. How to go live (and the public-repo checklist): [docs/DEPLOY.md](docs/DEPLOY.md).
