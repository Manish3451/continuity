# Whole-load run, 2026-12-24 (measured)

10 SYNTHETIC loads, one per kind of problem, sent through `service.ingest` (the same path as an upload).
Extraction mode: rules (no AI calls, $0). Expected answers were worked out by hand from the rules.
A load passes only if the problem codes, the status, the held dollars and the ready dollars all match.

| # | load | case | expected problems | got | held (want / got) | ready (want / got) | pass |
|---|---|---|---|---|---|---|---|
| 1 | LD-2001 | Clean load, nothing extra | none | none | $0 / $0 | $2,500 / $2,500 | ✅ |
| 2 | LD-2002 | Clean load with a lumper under the cap | none | none | $0 / $0 | $2,680 / $2,680 | ✅ |
| 3 | LD-2003 | POD missing | POD_MISSING | POD_MISSING | $2,500 / $2,500 | $0 / $0 | ✅ |
| 4 | LD-2004 | POD not signed | POD_UNSIGNED | POD_UNSIGNED | $2,500 / $2,500 | $0 / $0 | ✅ |
| 5 | LD-2005 | POD notes damage | OSD_NOTED | OSD_NOTED | $2,500 / $2,500 | $0 / $0 | ✅ |
| 6 | LD-2006 | Short delivery, no note written | OSD_NOTED | OSD_NOTED | $2,500 / $2,500 | $0 / $0 | ✅ |
| 7 | LD-2007 | Linehaul on rate con differs from TMS | LINEHAUL_MISMATCH | LINEHAUL_MISMATCH | $2,500 / $2,500 | $180 / $180 | ✅ |
| 8 | LD-2008 | Lumper above the rate con cap | LUMPER_OVER_CAP | LUMPER_OVER_CAP | $325 / $325 | $2,500 / $2,500 | ✅ |
| 9 | LD-2009 | Detention claimed above what the rate con allows | DETENTION_OVERCLAIMED | DETENTION_OVERCLAIMED | $340 / $340 | $2,500 / $2,500 | ✅ |
| 10 | LD-2010 | POD date one day off from TMS | DELIVERY_DATE_MISMATCH | DELIVERY_DATE_MISMATCH | $0 / $0 | $2,500 / $2,500 | ✅ |

Score: **10 / 10** loads fully right. Time: 0.2 s for all 10.

Caveat: clean, computer-made PDFs in one layout. This tests the rules and the wiring, not
reading messy real documents (see SCAN_RUN_FREE.md and EXTRACT_RUN.md for that).
