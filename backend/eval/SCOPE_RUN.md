# Scope run, 2026-12-19 (measured)

6 documents: the 5 SYNTHETIC LD-1042 files + 1 out-of-scope text (a lunch menu).
Cell = in-scope probability · predicted type · keep/drop (drop if < 0.15). ✅ = right type AND right keep/drop.

| file | expected | Jev | LLM (anthropic/claude-haiku-5.5) | keyword baseline |
|---|---|---|---|---|
| LD-1042_rate_confirmation.pdf | rate_confirmation | ✅ 0.98 · rate_confirmation · keep | ✅ 0.97 · rate_confirmation · keep | ✅ 1.00 · rate_confirmation · keep |
| LD-1042_pod.pdf | pod | ✅ 0.94 · pod · keep | ✅ 0.97 · pod · keep | ✅ 1.00 · pod · keep |
| LD-1042_lumper_receipt.pdf | lumper_receipt | ✅ 0.94 · lumper_receipt · keep | ✅ 0.97 · lumper_receipt · keep | ✅ 0.67 · lumper_receipt · keep |
| LD-1042_detention_receipt.pdf | detention_receipt | ✅ 0.96 · detention_receipt · keep | error: LLM answer missing fields: {'in_scope_probability': None} | ✅ 1.00 · detention_receipt · keep |
| loads.csv | load_csv | ✅ 0.96 · load_csv · keep | ✅ 0.97 · load_csv · keep | ✅ 1.00 · load_csv · keep |
| team_lunch_menu.txt | other | ✅ 0.00 · other · drop | ✅ 0.02 · other · drop | ✅ 0.00 · other · drop |

| | Jev | LLM | keyword |
|---|---|---|---|
| correct | 6/6 | 5/6 | 6/6 |
| total latency | 2435 ms | 4975 ms | 2 ms |
| total cost | $0.000158 | $0.000442 | $0 |

Jev cost is computed from its reported input tokens at the $0.042/M list price. LLM cost is what OpenRouter reported. Total spent this run: $0.000701.

Caveat: 6 clean synthetic documents is a smoke test, not an eval. The real eval (E6) uses varied layouts, scans and tricky out-of-scope files.
