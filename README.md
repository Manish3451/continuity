# Continuity AI

A back-office desk for small US freight brokers. It reads a load's papers (rate con, POD, lumper and detention receipts, the TMS export), checks them with fixed rules, holds the money lines that have a problem, chases the carrier by call or email draft, and builds an audit packet.

Status: working MVP. **All data in this repo is synthetic** (made-up companies, people and numbers). Nothing is deployed.

![Loads list](docs/screens/01-loads.png)

| line items, money held | evidence in the paper | simulated call, confirmed | audit packet |
|---|---|---|---|
| ![](docs/screens/02-ld1045-line-items.png) | ![](docs/screens/04-ld1042-documents.png) | ![](docs/screens/07-call-simulated.png) | ![](docs/screens/08-ld1042-audit-packet.png) |

More screens and a 2-minute click-through: [docs/DEMO.md](docs/DEMO.md) (and [docs/screens/demo.gif](docs/screens/demo.gif)).

## How it works

```
 papers ──▶ read ──▶ which paper? ──▶ pull out fields ──▶ check each value ──▶ 8 money rules
 PDF, scan,  pypdf,   keywords        label rules          its quote must       (no AI)
 photo, CSV  local    (LLM if         (LLM for unknown     be in the paper            │
             OCR      unsure, paid)   wording, paid)       and hold the value         ▼
                                                                          line items: ready or HELD
                                                                                      │
 audit packet ◀── problem closed ◀── typed confirmation ◀── call or email ◀── follow-up task
 (PDF)            rules run again    must quote the         the carrier
                                     carrier's own words
```

AI only reads papers. Plain code decides the money. Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Results

All measured, all on **synthetic** papers. Copied from [EVAL.md](EVAL.md), which has the full tables.

| eval | result | cost |
|---|---|---|
| 10 loads, clean PDFs: right problems, status, $ held, $ ready (all four must match) | 10 / 10 | $0 |
| same 10 loads as office scans (tilt, dust, JPEG) | 10 / 10 | $0 |
| same 10 loads as rough phone photos | 9 / 10, then **10 / 10** after a money-reading fix | $0 |
| same 10 loads in new wording (layout B), label rules only | 0 / 10 (expected: rules only know one layout) | $0 |
| layout B, rules + LLM | 0 / 10, then **10 / 10** after fixing paper-type detection | $0.0114 for the final run |
| follow-up calls, 12 simulated scenarios (keyword agent) | 12 / 12 right, 0 invented confirmations | $0 |

Limits: synthetic papers in two layouts are not real papers. The 12/12 call score is easy by design (the same person wrote the scripts and the keyword rules). Both failures above failed safe: money was held, never shown as ready by mistake. Next: real redacted papers ([docs/REAL_DOCUMENTS.md](docs/REAL_DOCUMENTS.md)).

## Website

`site/` is the public marketing site (plain HTML + one CSS file, no build step), served at `/` by the same FastAPI app; the React app lives at `/app/` (the site's "Log in" and "Try the live demo" links). Before going live, replace `hello@YOURDOMAIN` in `site/*.html` with your real address. The demo form has no server: it opens the visitor's email app.

## Run it locally

```bash
cd frontend && npm install && npm run build       # builds the web app into backend/static
cd ../backend && uv sync
uv run uvicorn app.main:app --port 8000           # http://localhost:8000 is the marketing site (site/), the app is at /app/
uv run pytest -q && uv run ruff check .           # tests use fakes, no API cost
```

Paid features stay off until you switch them on in `.env`, even if keys are there: `CALL_BRAIN=llm` (LLM call agent), `EXTRACT_MODE=rules+llm` (LLM reads unknown wording), `VLM_ENABLED=1` (vision LLM for poor scans).

## What is built, and what still needs your accounts

| feature | state |
|---|---|
| upload, reading, rules, line items, evidence, audit packet | built |
| call agent: simulated, typed, browser voice, or hand-off to Earshot | built |
| email follow-up | **drafts only**: Continuity writes the email, a person sends it ([docs/CONTRACT.md](docs/CONTRACT.md)) |
| real phone calls (Twilio) | built, tested against a fake Twilio; needs a Twilio account and a US number ([docs/PHONE.md](docs/PHONE.md)) |
| email inbox for carrier papers, Google login (invite only) | built, off until keys are set ([docs/LOGIN_AND_INBOX.md](docs/LOGIN_AND_INBOX.md)) |
| a US-English production voice, sending email, TMS links, invoicing | not built |
| real broker papers | not yet; safe intake and redaction are ready ([docs/REAL_DOCUMENTS.md](docs/REAL_DOCUMENTS.md)) |

## Deploy
Docker image, Render blueprint and CI are ready; nothing is deployed yet. How to go live (and the public-repo checklist): [docs/DEPLOY.md](docs/DEPLOY.md).
