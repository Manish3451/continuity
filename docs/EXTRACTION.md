# Extraction pipeline

How any incoming file becomes the shapes in `backend/app/models.py` (RateCon, POD, ...), which the rules then check.
Toolwise and Receipt are folded in here: **Toolwise** = picking the best parser and falling back when one fails; **Receipt** = never trusting an extracted value without evidence.

```
 file ─▶ 1 PARSE ─▶ 2 SCOPE ─▶ 3 CHUNK ─▶ 4 EXTRACT ─▶ 5 VERIFY ─▶ models.py shapes ─▶ rules
         by type    in/out?    text /     header +     evidence     (RateCon, POD, …)
         (router)   (Jev)      tokens /   line items   per field
                               per page               (Receipt)
```

## 1. Parse (router picks a parser by file type; falls back if it fails)

| file | first choice | fallback | free local option (built first) |
|---|---|---|---|
| .pdf with text | native text | LLMWhisperer / Azure DI Layout | pypdf |
| .pdf form | AcroForm fields | | pypdf |
| .pdf scanned (no text layer) | LLMWhisperer (high-quality, layout-preserving) | Azure Document Intelligence Layout, LlamaParse | marks `needs_ocr`; nothing free |
| .jpg .jpeg .png | LLMWhisperer | Azure DI; VLM for handwriting/stamps/photos | marks `needs_ocr` |
| .xls .xlsx | pandas (Excel parser) | | pandas + openpyxl |
| .csv | pandas (CSV parser) | | pandas |
| .doc .docx | LlamaParse | | python-docx (.docx only) |
| .txt | plain text | | built-in |

Every parser returns the same `ParsedDoc`: pages → lines (text, line number, confidence, bounding box, page angle), tables as DataFrames, form fields, and the name of the parser used.

**Techniques for hard documents**
- **Layout-preserving OCR:** plain OCR collapses the columns of a scanned document into word soup. LLMWhisperer keeps the layout, adds page-break markers and line numbers, and gives a confidence for each line.
- **Rotation-aware bounding boxes:** on rotated or skewed scans, highlights land in the wrong place. Azure DI returns the page angle; rotate the boxes before using them.
- **Tables:** rebuild Azure DI tables cell by cell into a DataFrame.
- **Vision LLM (VLM):** for handwriting, stamps, strike-throughs and photos of paper.
- **Auto VLM routing:** pages with low OCR confidence go to the VLM. Cover pages are dropped.
- **Native PDF forms, spreadsheets, long documents and messy line items** each get their own path.

## 2. Scope: is this file in scope?
- **Jev** (TypeSafe AI, `POST https://api.typesafe.ai/v1/systemone`): a `noul` question, "Is this a freight document (rate confirmation, POD/BOL, lumper or detention receipt, load export)?" It returns a probability from 0 to 1.
- **Drop the file only if the score is < 0.15.** Anything uncertain stays in, because dropping a real POD is worse than reviewing junk.
- **Jev errors or times out → fall back to the LLM** with the same question.
- A `choice` question in the same request gives the document type (Jev bills the document once and each question adds only its own tokens).
- A free keyword baseline exists to compare against.

## 3. Chunk
- **Text path:** token text splitter, **30,000 tokens per chunk, no overlap**. Optionally a custom separator per rule, or a chunk size derived from the model's output limit.
- **Token path (OCR):** OCR tokens carry (token id, page, text). Chunk by page span or about **400 token ids**. Each chunk gets a **context line from its neighbours**.
- **VLM path:** no chunking. Each PDF page is rendered to PNG and sent per image, **up to 5 pages per call**.

## 4. Extract
- **Header + body:** header fields (load #, dates, amounts) and line items.
- **Deterministic first:** label rules (e.g. "Linehaul rate:", "Time in:") for known layouts; free and exact.
- **LLM / VLM for the rest:** structured output into the `models.py` shapes.

## 5. Verify (the Receipt idea)
- Every value must point to its **evidence**: page, line and quote (and a box, for scans). A value whose quote isn't actually in the parsed text is rejected.
- Jev `score` / `box` can double-check a value; low confidence → an exception "needs human check", never a silent guess.

## Build order (stop and explain after each)

| # | what | cost |
|---|---|---|
| E1 ✅ | `ParsedDoc` shape + router + free parsers (pdf text, pdf forms, csv, xlsx, docx, txt) + detecting scans | free |
| E2 ✅ | Scope: keyword baseline + Jev adapter + LLM fallback; chunkers (text path, token path) | Jev/LLM need key + OK |
| E3 ✅ | Extract: deterministic label rules → LLM structured output; evidence per field | LLM needs key + OK |
| E4 ✅ | Verify + parser router that learns which parser works per document type (Toolwise) | free |
| E5 ✅ (RapidOCR + vision LLM instead of Azure) | Paid parsers for scans: LLMWhisperer, Azure DI Layout, VLM pages | keys + OK |
| E6 | Eval: about 30 documents in mixed layouts, scans and photos; field accuracy per parser | small |

Next: the chase-and-confirm loop (extraction → evidence → voice call → confirmation), see [FOLLOWUP.md](FOLLOWUP.md).
