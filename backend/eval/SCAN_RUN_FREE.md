# Scan extraction run, 2026-12-24 (measured)

Load LD-1042 (SYNTHETIC) as 4 degraded files made by `samples.write_scans`: an image-only PDF (tilted 2°), two JPEG scans (-3°, 2.5°), a phone-photo PNG (-4°). OCR = RapidOCR, local, CPU. Document type is given.

| file | parser | angle found | mean OCR conf | seconds | fields right (rules) |
|---|---|---|---|---|---|
| LD-1042_scan_rate_confirmation.pdf | pypdf+rapidocr | 1.8° | 0.994 | 1.21 | 9/10 |
| LD-1042_scan_pod.jpg | rapidocr | -3.1° | 0.947 | 0.69 | 7/8 |
| LD-1042_scan_lumper_receipt.jpg | rapidocr | 2.5° | 0.986 | 0.50 | 4/4 |
| LD-1042_scan_detention_receipt.png | rapidocr | -3.9° | 0.994 | 0.73 | 3/3 |

| mode | fields right | end-to-end | missed fields |
|---|---|---|---|
| rules | 23/25 | ✅ | rate_confirmation.dispatcher_email, pod.pieces_delivered |

Verify / check messages (rules mode):

- none

OCR speed: 0.78 s per page on average (first file includes loading the models).
LLM: not run (--no-llm). Total spent: $0.0000.

Caveat: synthetic scans of one clean layout. Real faxes, handwriting and stamps are harder.
