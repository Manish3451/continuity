# Continuity AI

**A back-office desk for small US freight brokers:** drop in the documents for a load (rate confirmation, POD, lumper and detention receipts, the TMS export) and get back **ready to bill** or a list of **exceptions** with reasons, plus the invoice lines, including accessorials the broker would otherwise forget to bill.

Status: **early MVP**. All sample data is **synthetic** (made-up companies and numbers).

## How it works

```
 files ─▶ parse ─▶ scope ─▶ chunk ─▶ extract ─▶ verify ─▶ reconcile (rules) ─▶ ready to bill / exceptions
          built    built    built    built      E4        built                  + invoice + carrier pay
```

- **Reconciliation** ([backend/app/rules.py](backend/app/rules.py)): 8 deterministic rules (missing documents, unsigned POD, damage/shortage on the POD, linehaul mismatch, lumper cap/duplicate, detention overclaimed, ...). No AI decides money.
- **Parsing** ([backend/app/extraction/parsers.py](backend/app/extraction/parsers.py)): picks a parser by file type and falls back when one fails. Free parsers today (PDF text and forms, CSV, Excel, Word, text); OCR for scans and photos comes next.
- Full extraction plan: [docs/EXTRACTION.md](docs/EXTRACTION.md). Chase & confirm (voice calls + confirmations): [docs/FOLLOWUP.md](docs/FOLLOWUP.md). Product roadmap: [ROADMAP.md](ROADMAP.md).

## Run it

```bash
cd backend
uv sync
uv run python -m app.cli --files   # writes the 5 sample files for load LD-1042 and reconciles them
uv run python -m app.cli --pipeline data/samples   # the files themselves: parse → scope → extract → reconcile
uv run pytest                      # 54 tests, no API keys, no cost (APIs are faked)
```

Sample load LD-1042 (synthetic) finds exactly the two planted problems:

```
[BLOCK] OSD_NOTED              POD notes a problem: 2 cartons damaged.
[BLOCK] DETENTION_OVERCLAIMED  Detention claimed $350.00, rate con allows $300.00
                               (6 h at receiver − 2 h free = 4 h × $75.00/h)
Bill customer $3,370 · Pay carrier $2,880 · Margin $490
```

## Results

**Scope check** (is this a freight document, and which type?), first measured run on 6 synthetic files: Jev 6/6, Claude Haiku 5.5 5/6 (one malformed answer), keyword baseline 6/6. Total cost $0.0007. Details: [backend/eval/SCOPE_RUN.md](backend/eval/SCOPE_RUN.md). Too few and too clean to compare the classifiers yet.

**Extraction** (load LD-1042, 22 fields, two clean digital layouts, measured 2026-12-19, [details](backend/eval/EXTRACT_RUN.md)):

| | layout A (rules written for it) | layout B (unseen wording) | cost |
|---|---|---|---|
| label rules (free) | 22/22 | **0/22** | $0 |
| Claude Haiku 5.5 alone | 22/22 | 22/22 | ~$0.001 |
| rules, then LLM for gaps | 22/22 | 22/22 | $0 on A, ~$0.001 on B |

All three correct runs end in exactly the two planted exceptions. One load is a smoke test, not proof: scans, photos and real broker documents come next.
No extraction accuracy numbers yet: they come with the eval in E6, measured on varied layouts and scans.
