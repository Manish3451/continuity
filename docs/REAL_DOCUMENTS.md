# Working with real documents (Sprint B3)

So far every eval used synthetic papers that we made ourselves. The next real test is real PODs,
rate cons and receipts from a broker. Real papers hold real people's names, phone numbers and
addresses, so they need care. This page is the safe way to do it.

## The three rules

1. Real files live only in `private_docs/` at the repo root. Git ignores that folder, so
   `git add .` cannot pick them up.
2. You work on **redacted copies**, never the originals.
3. The redaction map (`REDACTION_MAP.private.json`) holds the real names. It never leaves your
   laptop: no commit, no upload, no chat, no email.

```
 broker sends papers
        │
        ▼
 private_docs/raw/          originals (git-ignored)
        │  uv run python -m scripts.redact ../private_docs/raw ../private_docs/redacted
        ▼
 private_docs/redacted/     copies with names, phones, emails, addresses replaced
   ├─ *.pdf / *.jpg / *.csv
   └─ REDACTION_MAP.private.json    original → placeholder   (NEVER share)
        │  you look at every file by eye
        ▼
 evals and the app use the redacted copies only
```

## 1. Collect real papers safely

- Ask for permission in writing. Say what you will do: "test my software on your papers. I
  remove names and phone numbers first. I keep the copies on my laptop and never publish them."
- Ask for a small set: 5 to 10 loads that are already paid and closed. For each load, the rate
  con, the POD and any lumper or detention receipts. Ask for the TMS export too, if they can share it.
- Ask for papers with problems as well: a POD with a damage note, an unsigned POD, a lumper
  receipt above the cap. Those are what the rules must catch.
- Phone photos and faxes are welcome. They are the hard part.
- Take the files over a private channel (email or a shared drive). Do not use a public link.
- Save them straight into `private_docs/raw/`, one subfolder per load if you like.

## 2. Redact

```bash
cd backend
uv run python -m scripts.redact ../private_docs/raw ../private_docs/redacted
```

What happens to each kind of file:

| input | what the script does | output |
|---|---|---|
| PDF with text | reads the text (pypdf), replaces names etc., writes a **new** text PDF stamped "REDACTED COPY" | `.pdf` (the layout is not kept) |
| scanned PDF, JPG, PNG | reads it with the local OCR (RapidOCR), draws **black boxes** over the matched words, removes EXIF (GPS, phone model) | the same picture with black boxes |
| CSV | replaces whole columns by name (`carrier`, `customer`, `driver`, `*_phone`, `*_email`, `*address`) and checks every cell | `.csv` with the same columns |
| TXT | replaces the text | `.txt` |
| anything else (Word, Excel...) | skipped, with a message | nothing |

What gets replaced, with a placeholder that stays the same across all files:

| found | example | becomes |
|---|---|---|
| phone number | (312) 555-0147 | (555) 000-0001 |
| email | dispatch@acme.com | person1@redacted.example |
| person after a label (Dispatcher, Driver, Receiver signature, Signed by, Contact...) | Dispatcher: Chris Malone | Dispatcher: Person A |
| company after a label (Carrier, Broker, Hauler, Shipper, Consignee, Customer, Facility...) | Carrier: Acme Trucking LLC | Carrier: Carrier A |
| company with no label but ending in LLC / Inc / Corp / Co. / Ltd | ...paid by Acme Trucking LLC | ...paid by Company A |
| pickup or delivery stop | Pickup: Ridgeway Supply, Memphis TN | Pickup: Location A |
| street address | 1200 Commerce St, Suite 4 | [ADDRESS 1] |
| city, state, zip | Dallas, TX 75201 | [CITY 1] |
| MC / DOT number | MC #: 123456 | [MC/DOT 1] |

What is **kept**, because the rules need it: money, dates, times, load numbers, piece counts and
hours. The file names are redacted too ("Acme_LLC_pod.pdf" becomes "Carrier_A_pod.pdf").

No paid service is used. The script switches off the vision LLM and the LLM before it reads
anything, whatever your `.env` says.

Safety check: if you point the output at a folder git would track, the script stops and says so.

## 3. Check every file by eye

Redaction uses patterns, so it can miss things. Open every output file and look for:

- names in odd places: handwriting, stamps, a signature scrawl, a name with no label in front of it;
- logos and letterheads (a logo is a picture, OCR does not read it as a name);
- on images, a black box that is slightly too short or too long. OCR gives one box per word
  group, and the script guesses where a name sits inside it from the letter position, so a box
  can cover one letter too many or too few;
- barcodes and QR codes (they can encode the load and the company).

If you find a leak, either fix the file by hand (an image editor is fine) or delete it.

## 4. Never commit

`private_docs/` and `REDACTION_MAP*.json` are in `.gitignore`. Before every commit, run:

```bash
git status --short     # nothing under private_docs/ may appear
```

Do not paste text from real papers into an AI chat, an issue or a blog post. The redacted copies
are safer, not safe: a load number plus a date and a town can still point to a real shipment.

## 5. Run the evals on them

Run the free pipeline on a folder of redacted papers:

```bash
cd backend
uv run python -m app.cli --pipeline ../private_docs/redacted
```

It prints, for each load, the problems the rules found, the money held, and the money ready to
bill. It uses the free keyword scope and the label rules only.

To score it, write the expected answer for each load **by hand, before you run it**, the same way
as in `EVAL.md` (problem codes, status, dollars held, dollars ready). Keep that answer sheet in
`private_docs/` too, because it describes real loads. Put only the scores (for example "7 of 10
real loads right") and the anonymous reasons for failures into `EVAL.md`, and label them
"real, redacted".

You can also upload the redacted files in the web app (`#/upload`) and look at each load.

The LLM path (`EXTRACT_MODE=rules+llm`, `VLM_ENABLED=1`) sends text or page images to OpenRouter.
That is a paid call and it sends data out, so only use it with your explicit OK, on redacted
copies only, and with a spending limit on the key.

## Test it

`backend/tests/test_redact.py` checks the redaction on synthetic text only: names, phones, emails
and addresses are replaced; money, dates, times, load ids and counts survive; placeholders stay the
same across files; a 10-digit load number is not taken for a phone; CSV money columns are not
touched; image boxes cover only the matched part; the map file carries its warning; EXIF is dropped.
We also ran the synthetic LD-1042 papers through the redaction and then through the pipeline:
the redacted copies gave the same result as the originals (OSD_NOTED + DETENTION_OVERCLAIMED,
customer total $3,370).
