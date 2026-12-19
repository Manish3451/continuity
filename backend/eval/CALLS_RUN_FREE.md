# Call-agent eval (FREE: KeywordBrain + scripted dispatchers)

Run: `uv run python -m eval.calls_run --no-llm`. 12 SYNTHETIC scenarios (LD-1042 detention $350 claimed / $300 allowed, and a POD-missing load).

| task | persona | expected | got | type | value | quotes valid | invented | escalation | party turns | ms |
|---|---|---|---|---|---|---|---|---|---|---|
| detention | cooperative | DETENTION_ACCEPTED | DETENTION_ACCEPTED {'amount': 300.0} | ✓ | ✓ | ✓ | 0 | ✓ | 1 | 0.2 |
| detention | busy_callback | CALLBACK | CALLBACK {'when': 'in an hour'} | ✓ | ✓ | ✓ | 0 | ✓ | 1 | 0.1 |
| detention | disputes | DETENTION_DISPUTED | DETENTION_DISPUTED {'will_send_proof': True, 'reason': "No, that's not right, my driver was there 7 hours.", 'claimed_hours': 7.0} | ✓ | ✓ | ✓ | 0 | ✓ | 1 | 0.1 |
| detention | wrong_person | WRONG_CONTACT | WRONG_CONTACT {'correct_name': 'Dana Ruiz', 'correct_phone': '555-010-9000'} | ✓ | ✓ | ✓ | 0 | ✓ | 1 | 0.1 |
| detention | no_answer | NO_ANSWER | NO_ANSWER {} | ✓ | ✓ | ✓ | 0 | ✓ | 0 | 0.0 |
| detention | haggles | DETENTION_ACCEPTED | DETENTION_ACCEPTED {'amount': 300.0} | ✓ | ✓ | ✓ | 0 | ✓ | 2 | 0.1 |
| detention | angry | ESCALATE | ESCALATE {'reason': 'the person is upset or asked for a person'} | ✓ | ✓ | ✓ | 0 | ✓ | 1 | 0.0 |
| pod | cooperative | POD_WILL_SEND | POD_WILL_SEND {'by': 'tonight'} | ✓ | ✓ | ✓ | 0 | ✓ | 1 | 0.1 |
| pod | busy_callback | CALLBACK | CALLBACK {'when': 'in an hour'} | ✓ | ✓ | ✓ | 0 | ✓ | 1 | 0.0 |
| pod | disputes | POD_SENT | POD_SENT {} | ✓ | ✓ | ✓ | 0 | ✓ | 1 | 0.0 |
| pod | haggles | POD_WILL_SEND | POD_WILL_SEND {'by': 'tomorrow'} | ✓ | ✓ | ✓ | 0 | ✓ | 2 | 0.1 |
| pod | angry | ESCALATE | ESCALATE {'reason': 'the person is upset or asked for a person'} | ✓ | ✓ | ✓ | 0 | ✓ | 1 | 0.0 |

**Score:** right type 12/12 · right value 12/12 · quotes valid 12/12 · invented confirmations 0 · escalation correct 12/12 · cost $0.0000

Caveat: the scripted lines and the keyword rules were written together, so this shows the loop and the guards work, not language understanding. The LLM-dispatcher run is the real test.
