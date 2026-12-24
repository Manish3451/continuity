# Harder papers run, 2026-12-24 (measured)

The 10 SYNTHETIC loads from LOADS_RUN.md, four ways. Extraction: local OCR (RapidOCR) + label rules.
No AI calls, $0. A cell passes only if problem codes, status, held $ and ready $ all match the
hand-worked answer.

| # | case | clean | scan | rough | layout_b |
|---|---|---|---|---|---|
| 1 | Clean load, nothing extra | ✅ | ✅ | ✅ | ❌ got POD_MISSING, RATE_CON_MISSING, held $2,500 |
| 2 | Clean load with a lumper under the cap | ✅ | ✅ | ✅ | ❌ got POD_MISSING, RATE_CON_MISSING, held $2,500 |
| 3 | POD missing | ✅ | ✅ | ✅ | ❌ got POD_MISSING, RATE_CON_MISSING, held $2,500 |
| 4 | POD not signed | ✅ | ✅ | ✅ | ❌ got POD_MISSING, RATE_CON_MISSING, held $2,500 |
| 5 | POD notes damage | ✅ | ✅ | ✅ | ❌ got POD_MISSING, RATE_CON_MISSING, held $2,500 |
| 6 | Short delivery, no note written | ✅ | ✅ | ✅ | ❌ got POD_MISSING, RATE_CON_MISSING, held $2,500 |
| 7 | Linehaul on rate con differs from TMS | ✅ | ✅ | ✅ | ❌ got POD_MISSING, RATE_CON_MISSING, held $2,500 |
| 8 | Lumper above the rate con cap | ✅ | ✅ | ✅ | ❌ got POD_MISSING, RATE_CON_MISSING, held $2,500 |
| 9 | Detention claimed above what the rate con allows | ✅ | ✅ | ✅ | ❌ got POD_MISSING, RATE_CON_MISSING, held $2,500 |
| 10 | POD date one day off from TMS | ✅ | ✅ | ✅ | ❌ got POD_MISSING, RATE_CON_MISSING, held $2,500 |
| | **score** | **10 / 10** | **10 / 10** | **10 / 10** | **0 / 10** |
| | seconds | 0.1 | 16.8 | 15.0 | 0.1 |

What each column is:

- clean: the B1 PDFs with a text layer.
- scan: office-scanner quality. Rate con as an image-only PDF, POD and lumper as JPEG, detention as a PNG photo; 2–4° tilt, grey paper, dust.
- rough: a bad phone photo. 6–7° tilt, stronger blur, JPEG quality 30–35.
- layout_b: clean PDFs, but the same facts in different words (sentences, 12-hour times, other labels). The label rules were not written for it.

