# Architecture

One FastAPI app (`backend/`) serves the API and the built React app (`frontend/` builds into
`backend/static/`). Data lives in one SQLite file. Everything below runs on a laptop for free;
the paid parts (marked PAID) are off unless you switch them on in `.env`.

## 1. The whole path of one load

```
 upload (#/upload, /api/upload)   or   email inbox (/api/inbox/webhook)   or   demo (/api/demo/reset)
   │  files: PDF, scan, photo, CSV, Excel, Word
   ▼
 service.ingest()                                    backend/app/api/service.py
   │
   ├─ 1 PARSE   parsers.parse_file()                 backend/app/extraction/parsers.py
   │            pypdf (text PDFs) ─▶ RapidOCR (scans, photos; local, free) ─▶ vision LLM (PAID, off)
   │            result: ParsedDoc = pages ─▶ lines (text, page, line no, OCR confidence, box)
   │
   ├─ 2 OCR     ocr.parse_rapidocr()                 backend/app/extraction/ocr.py
   │            render page ─▶ word boxes ─▶ find the tilt ─▶ straighten ─▶ group into rows
   │
   ├─ 3 SCOPE   scope.upload_scope()                 backend/app/extraction/scope.py
   │            "is this a freight paper, and which kind?"  keywords first;
   │            if the keywords are unsure, ask the LLM (PAID, only when switched on)
   │
   ├─ 4 EXTRACT extract.extract()                    backend/app/extraction/extract.py
   │            label rules ("Time in: 08:00") ─▶ LLM fills only the missing fields (PAID, off)
   │            every value carries Evidence(page, line, quote)
   │
   ├─ 5 VERIFY  verify.py                            backend/app/extraction/verify.py
   │            the quote must be in the paper AND contain the value, or the value is dropped
   │
   └─ group by load id  pipeline.py ─▶ LoadBundle
   ▼
 6 RULES      rules.reconcile(bundle)                backend/app/rules.py      (no AI)
              8 checks, in RULES: papers present (rate con, POD), load delivered, POD signed,
              damage or shortage (OS&D), linehaul matches TMS, delivery date matches,
              lumper (receipt, cap), detention (hours x rate vs the claim)
              ─▶ LoadResult: exceptions + customer invoice + carrier pay
   ▼
 7 LINE ITEMS views.line_items(), views.money()     backend/app/api/views.py
              each money line is "ready" or "HELD" by the exception that blocks it
   ▼
 8 FOLLOW-UP  followup/tasks.py                      one task per fixable exception
              contact (from the rate con), facts (numbers + quotes), what to ask
   ▼
 9 CHASE      call: calls/session.py + brains.py + tools.py   (keyword brain free, LLM brain PAID)
                    simulated dispatcher, typed, browser voice, Earshot hand-off,
                    or a real phone call through Twilio (integrations/twilio_voice.py, needs keys)
              email: followup/email.py   templates only, a DRAFT; a person sends it
   ▼
10 CONFIRM    tools.record_confirmation()            the carrier's exact words must be in a turn
              followup/resolve.py                    apply it (e.g. detention = $300),
                                                     run the rules again, close or reopen
   ▼
11 PACKET     packet.build_packet()                  backend/app/packet.py
              PDF: money, exceptions + how each closed, call transcripts, audit trail, source files
```

## 2. The data model

```
 Store (backend/app/store.py) ── SQLite: data/continuity.db
   │  tables: loads (json per load), files (original bytes), earshot_jobs, inbox_messages
   │
   └─ LoadState  (one per load id)
        ├─ documents    DocRecord per file: type, parser, fields + Evidence, warnings
        ├─ bundle       LoadBundle (models.py)
        │                 record      LoadRecord     from the TMS csv (customer side)
        │                 rate_con    RateCon        carrier side: linehaul, detention terms, lumper cap, dispatcher
        │                 pod         POD            times in/out, pieces, OS&D notes, signed?
        │                 lumper[]    LumperReceipt
        │                 detention[] DetentionReceipt
        ├─ overrides    money agreed on a call (detention → $300)
        ├─ result       LoadResult: exceptions[] (code, severity, evidence), invoice lines, carrier lines
        ├─ resolutions  code → who closed it, how, a snapshot of the evidence
        ├─ tasks[]      FollowUpTask (followup/models.py): contact, facts, ask, allowed confirmations, status
        ├─ calls[]      CallRecord: turns[] (who, text), confirmations[] (type, value, quote)
        └─ audit[]      AuditEvent: when, who ("system", "carrier:Chris Malone", a user), what
```

The rules only read `LoadBundle`. They never care whether a value came from a label rule, OCR
or an LLM. That is why you can swap the reader without touching the money logic.

## 3. Where AI is used, and where it is not

```
                    free / exact                         AI (PAID, off by default)
                    ────────────                         ─────────────────────────
 read the paper     pypdf, RapidOCR (local model)        vision LLM for very poor scans   VLM_ENABLED=1
 which paper?       keywords                             LLM when keywords are unsure     (with LLM key)
 pull out fields    label rules                          LLM for unknown wording          EXTRACT_MODE=rules+llm
 check the value    verify.py (quote must hold it)       ─
 decide the money   rules.py                             NEVER
 the call agent     KeywordBrain                         LLMBrain                         CALL_BRAIN=llm
 email draft        templates                            ─
 confirm            tools.py guards (quote check)        NEVER (the guard checks the LLM too)
 packet             packet.py                            ─
```

The one rule: **AI may read, code decides.** An LLM can be wrong, so everything it returns is
checked by code (the quote must be in the paper; a confirmation must quote the carrier). When a
check fails, the money stays held. It is never shown as ready by mistake.

## 4. The web app

```
 frontend/src/App.tsx (hash router)
   #/                     LoadsPage       all loads, money held / ready
   #/upload               UploadPage
   #/followups            FollowupsPage   every open task on every load
   #/packets              PacketsPage
   #/loads/:id            LoadPage ─┬─ (overview)  OverviewPage   what blocks billing, next step
                                    ├─ /lines      LinesPage      customer vs carrier lines, held or ready
                                    ├─ /docs       DocsPage       parsed lines, which field came from where
                                    ├─ /followups  LoadTasksPage
                                    ├─ /call       CallPage       simulate · talk · type · Earshot · phone
                                    ├─ /email      EmailPage      the draft, copy or open in a mail app
                                    └─ /packet     PacketPage
```

Login (Supabase, Google, invite only) wraps all of this when `SUPABASE_JWT_SECRET` is set;
otherwise there is no login. See [LOGIN_AND_INBOX.md](LOGIN_AND_INBOX.md).

## 5. Outside the app

| piece | file | needs |
|---|---|---|
| Earshot hand-off (the user's voice-agent app runs the call) | `integrations/earshot.py`, [EARSHOT_HANDOFF.md](EARSHOT_HANDOFF.md) | Earshot running, a shared secret |
| Twilio phone calls | `integrations/twilio_voice.py`, [PHONE.md](PHONE.md) | Twilio account + US number |
| email inbox | `integrations/inbox.py`, [LOGIN_AND_INBOX.md](LOGIN_AND_INBOX.md) | an inbound-email service, `INBOX_SECRET` |
| redaction of real papers | `backend/scripts/redact.py`, [REAL_DOCUMENTS.md](REAL_DOCUMENTS.md) | nothing (local) |
| deploy | `Dockerfile`, `render.yaml`, [DEPLOY.md](DEPLOY.md) | a Render account (not deployed) |
