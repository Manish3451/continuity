# Extraction run, 2026-12-19 (measured)

Load LD-1042 (SYNTHETIC), 4 PDFs, 25 fields. The document type is given. End-to-end ✅ = the rules then find exactly DETENTION_OVERCLAIMED + OSD_NOTED with the right totals.

| layout | mode | fields right | end-to-end | cost | missed fields |
|---|---|---|---|---|---|
| A (rules written for it) | rules | 25/25 | ✅ | $0.0000 | - |
| B (unseen wording) | rules | 2/25 | ❌ POD_MISSING, RATE_CON_MISSING | $0.0000 | rate_confirmation.load_id, rate_confirmation.carrier_name, rate_confirmation.linehaul, rate_confirmation.detention_rate_per_hour, rate_confirmation.detention_free_hours, rate_confirmation.lumper_reimbursable, rate_confirmation.lumper_max, rate_confirmation.dispatcher_phone, pod.load_id, pod.delivery_date, pod.arrived_at, pod.departed_at, pod.pieces_expected, pod.pieces_delivered, pod.osd_notes, pod.receiver_signed, lumper_receipt.load_id, lumper_receipt.amount, lumper_receipt.date, lumper_receipt.facility, detention_receipt.load_id, detention_receipt.amount, detention_receipt.hours_claimed |

LLM: not run (--no-llm). Total spent: $0.0000.

Caveat: one load in two clean digital layouts. Scans, photos and real broker documents come in E5/E6.
