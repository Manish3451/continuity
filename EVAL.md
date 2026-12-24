# Eval

All test data is SYNTHETIC (made-up companies, every PDF stamped "SYNTHETIC SAMPLE"). All numbers below were measured.

## Main eval: does the desk decide each load right? (Sprint B1)

`cd backend && uv run python -m eval.loads_run` (free, no AI calls). Full table: [backend/eval/LOADS_RUN.md](backend/eval/LOADS_RUN.md).
The expected answers were worked out by hand from the rules, not by running the code.
A load passes only if all four are right: problem codes, status, dollars held, dollars ready to bill.

| # | input (one load's papers) | expected | got | pass? |
|---|---|---|---|---|
| 1 | Clean load | no problems, $2,500 ready | same | ✅ |
| 2 | Clean, lumper $180 under the $250 cap | no problems, $2,680 ready | same | ✅ |
| 3 | No POD | POD_MISSING, $2,500 held | same | ✅ |
| 4 | POD not signed | POD_UNSIGNED, $2,500 held | same | ✅ |
| 5 | POD notes "3 cartons crushed" | OSD_NOTED, $2,500 held | same | ✅ |
| 6 | 18 of 20 cartons, no note | OSD_NOTED, $2,500 held | same | ✅ |
| 7 | Rate con $2,100, TMS $2,000 | LINEHAUL_MISMATCH, $2,500 held, $180 lumper ready | same | ✅ |
| 8 | Lumper $325, cap $200 | LUMPER_OVER_CAP, $325 held, $2,500 ready | same | ✅ |
| 9 | 6 h wait, carrier claims $350, allowed $300 | DETENTION_OVERCLAIMED, $340 detention held, $2,500 ready | same | ✅ |
| 10 | POD date a day off from TMS | DELIVERY_DATE_MISMATCH (warning only), $2,500 ready | same | ✅ |

Score: **10 / 10**. Date / version: 2026-12-24, Sprint B1, rules mode, $0.

Does the eval catch bugs? Yes: with the lumper cap check switched off on purpose, case 8 failed (it showed $325 as ready to bill instead of held). Score dropped to 9/10.

These 10 cases also run as tests (`backend/tests/test_loads_eval.py`), so CI fails if a rule breaks.

What failed and why: nothing failed. That is expected for clean computer-made PDFs in one layout. This tests the rules and the wiring, not messy real documents. The hard part is reading real documents, covered below.

## Harder papers: the same 10 loads as scans, photos and new wording (Sprint B2)

`cd backend && uv run python -m eval.loads_hard_run` (free: local OCR, no AI). Full table: [backend/eval/LOADS_HARD_RUN_FREE.md](backend/eval/LOADS_HARD_RUN_FREE.md).

| version of the papers | before the fix | after the fix |
|---|---|---|
| clean PDFs | 10 / 10 | 10 / 10 |
| office scans (2–4° tilt, grey paper, dust, JPEG, image-only PDF) | 10 / 10 | 10 / 10 |
| rough phone photos (6–7° tilt, blur, JPEG quality 30–35) | 9 / 10 | **10 / 10** |
| layout B (same facts, different wording), label rules only | 0 / 10 | 0 / 10 |
| layout B, rules + LLM (PAID) | 0 / 10 | **10 / 10** |

What failed and why:
- **Rough photo, LD-2008.** OCR read "$2,100.00" as "$2.100.00", and the money reader turned that into $2.10. The rule then saw "rate con $2.10 vs TMS $2,100" and held the whole load. The fix: with two or more separators and 2 digits after the last one, the last separator is the decimal point. After that, the verify step still rejected the value because it read numbers its own way. Both now share one function, `verify.parse_number`, so they cannot disagree. New tests are in `test_extract.py` and `test_verify.py`.
- **Layout B with label rules only: 0/10.** The rules look for "Carrier:" and "Linehaul rate:", and layout B says "Hauler:" and "Total carrier pay". Reading unfamiliar wording is the LLM's job, so this is expected.
- **Layout B with the LLM (PAID, `--llm`): 0/10, then 10/10.** Full story: [backend/eval/LOADS_HARD_RUN_LLM.md](backend/eval/LOADS_HARD_RUN_LLM.md).
  - The LLM could read the papers. The problem was the step before it: uploads decided the paper type with keywords only, which called the rate con a "lumper receipt" (it mentions lumper fees) and dropped the POD.
  - The fix: when the keywords are unsure, ask the LLM what kind of paper it is (`scope.upload_scope`). That helped, but the LLM classifier was right only 23/30 times. It sometimes said "in scope, type other" or gave a broken answer.
  - A clearer prompt took it to 28/30. One retry on a contradictory or broken answer took it to 30/30.
  - Final run: **10/10 for $0.0114**. Total spent on all B2 paid runs: about $0.04.
  - The earlier extraction eval (22/22 on layout B) missed all this because it *gave* the LLM the paper type. Testing the whole path found it.
- **Both failures failed safe.** Money was held, never shown as ready by mistake.

## Other evals (earlier sprints)

| what | file | result |
|---|---|---|
| Field extraction, layout A (the rules were written for it) | [EXTRACT_RUN_FREE.md](backend/eval/EXTRACT_RUN_FREE.md) | rules 25/25 fields, $0 |
| Field extraction, layout B (unseen wording) | [EXTRACT_RUN_FREE.md](backend/eval/EXTRACT_RUN_FREE.md), [EXTRACT_RUN.md](backend/eval/EXTRACT_RUN.md) | rules 2/25 (fails); LLM 22/22 for $0.0012 |
| Scans and a phone photo (OCR) | [SCAN_RUN_FREE.md](backend/eval/SCAN_RUN_FREE.md) | rules 23/25 fields, rules still decide the load right |
| Follow-up calls, 12 simulated scenarios | [CALLS_RUN_FREE.md](backend/eval/CALLS_RUN_FREE.md) | 12/12 right type and value, 0 invented confirmations |
| Is this a freight document? | [SCOPE_RUN.md](backend/eval/SCOPE_RUN.md) | see file |

Biggest gap: no real (non-synthetic) documents yet. Sprint B2 and B3 address this.
