# Scope (fill this BEFORE building)

- **Problem:** after a load delivers, a small broker's back office chases PODs and receipts, checks them against the rate con by hand, and forgets to bill some accessorials.
- **Who it is for:** US freight brokerages doing 10–30 loads a day; the user is the billing or ops person.
- **The ONE core feature:** upload the documents for one load → get a status (ready to bill / exceptions), with the reasons and an audit packet.
- **Done means (a check anyone could run):**
  `cd backend && uv run pytest` passes, and uploading the 5 sample documents of load LD-1042 (synthetic) shows exactly two exceptions, *damage noted on POD* and *detention overclaimed ($350 claimed, $300 allowed)*, and a downloadable packet.
- **Out of scope (not this MVP):** real-world extraction (the next step, which you lead), voice follow-up, email intake, TMS, invoicing, login.

## MVP milestones (stop and explain after each)

| # | milestone | done when |
|---|---|---|
| M1 | Sample documents + schemas + reconciliation rules + command line | `uv run python -m app.cli` prints LD-1042's exceptions; rule tests pass |
| M2 | Placeholder reader (our own PDF layouts only) + load matching + API + audit packet PDF | upload 5 files via `/docs`, get the result and the packet |
| M3 | Simple web page: upload, exceptions, resolve, download packet | the whole flow works in the browser |
| next | **Real extraction** (your guidance): classify + extract real-world documents, LLM with your OK | measured field accuracy on varied layouts |

## Key decision
The rate con is broker↔carrier (what we pay). The load CSV (a TMS export) holds the customer side (what we bill). We check both.
All sample data is **synthetic** and labelled synthetic.
