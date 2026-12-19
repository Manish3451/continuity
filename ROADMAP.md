# Continuity AI: roadmap

**Product:** a POD-to-invoice and accessorial recovery desk for small US freight brokers (10–30 loads a day).
**The core:** document intelligence + rule-based reconciliation + exception management. Voice is the add-on that makes it chase problems on its own.

Each sprint is 2–3 days. After every milestone I stop, explain what was built, and you read the code before we continue.

```
 Sprint 1         Sprint 2          Sprint 3          Sprint 4           Sprint 5            Sprint 6+
 docs + rules  →  AI extraction  →  UI + packet    →  eval + demo     →  voice follow-up  →  pilot-ready
 (no AI yet)      (LLM, with OK)    (dashboard)       (10 loads)         (Earshot)           (email, OCR, real docs)
 └──────────────── Milestone 1: upload 5 docs → packet ───────────────┘
```

---

## Before Sprint 1: decisions (half a day)

1. **Where do the customer's billing terms come from?** The rate confirmation is between the broker and the *carrier*. The invoice goes to the *shipper*. Recovering accessorials means billing the shipper for lumper or detention the broker paid the carrier. **Proposal:** the load CSV (a TMS export) holds the customer rate and the customer's accessorial terms. The rate confirmation holds the carrier's terms. We reconcile both sides.
2. **Sample data.** We have no real broker documents yet, so we generate synthetic ones, label them synthetic everywhere, and swap in real ones as soon as a broker shares some.
3. **Reuse.** Copy the pipeline shape and stack from Matchbook (FastAPI, uv, pytest, React, upload → worker → review queue).

---

## Sprint 1: documents + deterministic reconciliation (no AI, no cost)

**Goal:** the rules engine works on clean, already-extracted data.

- M1.1 **Synthetic load LD-1042**: 5 documents (rate confirmation PDF, POD PDF with "2 cartons damaged", lumper receipt $180, detention receipt $350, load CSV). Plus a generator for more loads, with planted problems.
- M1.2 **Schemas** (Pydantic): one per document type, plus `Load` and `Exception`. This is the contract every later step fills in.
- M1.3 **Text extraction baseline**: pdfplumber + regex for our own layouts. Free, and it gives us a number to beat later.
- M1.4 **Load matching**: link each document to a load by load number, PRO, BOL or PO, with a confidence score. Anything unmatched goes to an "unassigned" exception.
- M1.5 **Reconciliation rules** (plain Python, each one a small tested function):
  | rule | example exception |
  |---|---|
  | required docs present | "POD missing" |
  | POD signed and dated | "POD unsigned" |
  | OS&D notation on POD | "2 cartons damaged: hold invoice / claim?" |
  | lumper allowed and receipt attached | "lumper $180 has no receipt" |
  | detention = (out − in − free time) × hourly rate | "claimed $350, rate con allows $300" |
  | amounts match rate con / customer rate | "rate con $2,400 ≠ CSV $2,350" |
  | load status = delivered | "CSV says in transit" |
- M1.6 **Load status**: `ready_to_bill` or `exceptions` (with reasons).

**Done when:** `uv run pytest` passes, and LD-1042 run from the command line prints the expected exceptions.

---

## Sprint 2: AI document intelligence

**Goal:** read documents that don't match our templates.

- M2.1 **Classify**: which of the 5 document types is this file?
- M2.2 **Extract**: LLM fills the Sprint 1 schemas (structured output), with a source quote for each field so a human can check it.
- M2.3 **Validate**: arithmetic and format checks without AI (dates, totals, signatures present). The LLM reads; the rules decide.
- M2.4 **Compare** regex vs LLM on field accuracy (measured numbers only).

**Cost:** about $0.05–0.20 for the whole eval run on a cheap model. **Needs your API key in `.env` with a credit limit, and your OK before the first paid call.**

---

## Sprint 3: exception dashboard + audit packet

- M3.1 **API**: upload documents for a load, get its status, list exceptions, resolve an exception (with a note and who resolved it).
- M3.2 **Simple UI**: a loads list with status chips → a load page with its documents, extracted fields, and exceptions → Resolve button.
- M3.3 **Audit packet**: one PDF per load: summary, reconciliation table, exceptions and how they were resolved, all source documents attached, and an audit trail (who/what/when).
- M3.4 **Audit log**: every extraction, rule result and human action is stored.

**Done when:** you can upload LD-1042's 5 files in the browser and download its packet.

---

## Sprint 4: eval + demo (Milestone 1 complete)

- M4.1 **EVAL.md**: 10 synthetic loads with planted problems (missing POD, unsigned POD, damage, detention overbilled, lumper without receipt, amount mismatch, document for the wrong load, duplicate receipt, a clean load, a messy photo scan). Expected result for each; score = exceptions caught / wrongly flagged.
- M4.2 **Demo**: a 2-minute screen recording of LD-1042 from upload to packet. This is the sales asset.
- M4.3 **README + write-up**: what was built, what broke, what was learned.

---

## Sprint 5: voice follow-up (P1)

- M5.1 An exception like "POD missing" creates a **follow-up task** (who to contact, what to ask for, by when).
- M5.2 **Earshot's duplex agent** calls the carrier or driver: "We need the signed POD for load LD-1042, can you send it to pods@…?" Transcript and outcome are saved onto the load.
- M5.3 Start with **email follow-up first** (cheaper, no consent issues), voice second.
- **Compliance check before any real call:** FCC 2024 ruling, AI-generated voices count as "artificial" under the TCPA; get consent and disclose the AI at the start of the call. Calls to carriers are business calls, but check anyway.
- Needs Earshot's native English voice + Twilio (already on the Earshot roadmap).

---

## Sprint 6+: pilot-ready (for the $1,000 shadow pilot)

- **Email ingestion**: a forwarding inbox (e.g. `docs@broker.continuity…`) whose attachments flow into the pipeline.
- **Photos and scans**: OCR / vision model for phone pictures of PODs.
- **Real documents**: get 20–50 anonymised real documents from a broker; re-run the eval on them.
- **Shadow mode**: run alongside the broker's team for 14 days; measure hours saved, exceptions caught, and accessorial dollars recovered.
- **Security basics**: login, one account per broker, documents encrypted at rest, delete on request.

## Later (not now)
TMS integrations (e.g. McLeod, Aljex, Tai, Revenova), pushing approved invoices to QuickBooks, multi-broker accounts.

---

## Business track (in parallel, a few hours a week)

| when | what |
|---|---|
| Sprint 1–2 | 10 discovery conversations with small brokers (LinkedIn, freight forums). Ask: how many loads wait on a POD? How many accessorials go unbilled? |
| Sprint 3–4 | Show the demo to the same people; ask for anonymised sample documents |
| Sprint 5–6 | Offer the paid 14-day shadow pilot ($1,000) to 2–3 of them |

**The number to prove in the pilot:** accessorial dollars recovered per month vs the $1,000–2,000 retainer.

---

## What I will not do without your OK
Paid API calls, deployment, publishing, sending emails, or placing real phone calls.
