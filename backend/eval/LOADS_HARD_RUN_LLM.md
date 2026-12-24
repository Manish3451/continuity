# Harder papers run with the LLM, 2026-12-24 (measured, PAID)

Layout B only: the 10 SYNTHETIC loads, same facts, different wording. Extraction: rules+llm
(the rules read what they can, the LLM fills the gaps, every value is checked against a quote).
Model: anthropic/claude-haiku-5.5.

| # | case | layout_b, rules+llm |
|---|---|---|
| 1 | Clean load, nothing extra | ✅ |
| 2 | Clean load with a lumper under the cap | ✅ |
| 3 | POD missing | ✅ |
| 4 | POD not signed | ✅ |
| 5 | POD notes damage | ✅ |
| 6 | Short delivery, no note written | ✅ |
| 7 | Linehaul on rate con differs from TMS | ✅ |
| 8 | Lumper above the rate con cap | ✅ |
| 9 | Detention claimed above what the rate con allows | ✅ |
| 10 | POD date one day off from TMS | ✅ |

Score: **10 / 10**. Time: 94.0 s. Spent: $0.0114 (cap $0.10).

How it got here (all PAID runs on 2026-12-24, same model, total about $0.04):

| run | change | score | spent |
|---|---|---|---|
| 1 | none: uploads used only the keyword classifier | 0 / 10 | $0.0027 |
| 2 | ask the LLM what kind of paper it is when the keywords are unsure | 3 / 10 | $0.0084 |
| 3 | same, plus a record of every file (diagnosis) | 4 / 10 | $0.0080 |
| 4 | clearer classifier prompt + one retry on a contradictory or broken answer | **10 / 10** | $0.0114 |

Classifier alone, 6 layout B papers × 5 tries each: 23/30 right before the changes, 28/30 with the clearer
prompt, 30/30 with the prompt and the retry (about $0.009 for these three checks).

Caveat: one run of 10 synthetic loads. Hosted models vary between runs even at temperature 0, so
10/10 here does not mean it can never fail. Real documents still need testing.
