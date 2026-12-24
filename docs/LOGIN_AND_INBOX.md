# Login and the email inbox (Sprint D)

Two optional features. Both are **off** until you put values in `.env`, so nothing changes for the demo.

| feature | what it does | switch on with |
|---|---|---|
| Email inbox | carriers email PODs and receipts; the app reads the attachments like an upload | `INBOX_SECRET` |
| Login | only invited people (Google accounts) can open the app | `SUPABASE_JWT_SECRET` (+ `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `ALLOWED_EMAILS`) |

Code: `backend/app/integrations/inbox.py`, `backend/app/api/inbox_routes.py`, `backend/app/auth.py`, `frontend/src/auth.ts`. Exact API shapes: `docs/CONTRACT.md`, section "Sprint D".

---

## 1. The email inbox

### The idea

```
carrier ──email "POD for LD-1042" + pod.pdf──▶ docs@yourbroker.com
                                                    │  (an inbound-email service owns this address)
                                                    ▼
                                    Postmark / SendGrid / Mailgun
                                                    │  turns the email into an HTTP POST
                                                    ▼
                                    small adapter (renames fields, adds the secret header)
                                                    │  POST /api/inbox/webhook
                                                    │  X-Inbox-Secret: <INBOX_SECRET>
                                                    ▼
                                    Continuity: check secret ─▶ seen this Message-ID? ─▶ ingest()
                                                    │
                                                    ▼
                                    LD-1042 gets the POD, rules re-run, audit says "email:dispatch@carrier.com"
```

### What the app does with an email

1. **Checks the secret.** No `INBOX_SECRET` in `.env` → answers 503 "inbox not configured" (safe default: an open inbox would let anyone add files). Wrong or missing `X-Inbox-Secret` header → 401. The compare uses `hmac.compare_digest`, which takes the same time for any wrong guess, so an attacker cannot guess it letter by letter.
2. **Takes the attachments.** PDF, JPG, PNG and CSV are kept. A TIFF (what fax-to-email services send) is turned into one PDF. HEIC (iPhone photos) is skipped with a reason, because no HEIC reader is installed. Images under 10 KB shown inside the email body (signature logos) are skipped.
3. **Reads each email once.** Every email has a `Message-ID` header. The app remembers ids in the SQLite table `inbox_messages`; the same email again returns `"duplicate": true` and adds nothing. No id? It uses a fingerprint (SHA-256) of the content instead.
4. **Ingests** with the same code as the Upload button (`service.ingest`), so files are matched to loads by load number.

### Two endpoints

```
POST /api/inbox/email      the whole raw email (.eml), for scripts and providers that forward raw MIME
POST /api/inbox/webhook    JSON: {"from", "subject", "message_id", "attachments": [{"filename", "content_base64"}]}
```

Try it locally (after setting `INBOX_SECRET=some-long-random-text` in `.env` and restarting):

```bash
curl -X POST http://localhost:8010/api/inbox/email \
  -H "X-Inbox-Secret: some-long-random-text" \
  -H "Content-Type: message/rfc822" --data-binary @some_email.eml
```

(Save any email from your mail app as `.eml` to get a test file. In tests we build them with Python's `email` package: `backend/tests/test_inbox.py`.)

### What you must do

1. Make a secret: `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`. Put it in `.env` as `INBOX_SECRET=...` (and in the deploy's environment settings). Never in git.
2. Pick an inbound-email service. All three below have a free or cheap tier; check current pricing yourself before signing up.
   - **Postmark inbound**: posts JSON. Close to our webhook shape; the adapter renames `From`, `Subject`, `MessageID`, `Attachments[].Name / Content / ContentType / ContentID`.
   - **SendGrid Inbound Parse**: posts a multipart form. With its "raw" option the whole email arrives in one field, which the adapter can pass straight to `/api/inbox/email`.
   - **Mailgun routes**: posts a multipart form with the attachments as files; the adapter base64-encodes them for `/api/inbox/webhook`.
3. Point a domain or subdomain's MX record at the service (its docs show how), e.g. `docs@in.yourbroker.com`.
4. The adapter: most providers cannot add our custom `X-Inbox-Secret` header themselves, so a tiny piece of code sits between them and us (a serverless function, or a small extra route later). It maps their field names onto ours and adds the header. About 20 lines per provider. Not built yet: the webhook is "compatible in spirit", not plug-and-play.

---

## 2. Login with Google (Supabase)

### The idea

```
you ──open app──▶ Continuity ──/api/health says auth_required──▶ Sign-in page
                                                                     │ "Sign in with Google"
                                                                     ▼
      Supabase /auth/v1/authorize?provider=google ──▶ Google account chooser
                                                                     │
      back to the app with  #access_token=eyJ...  ◀──────────────────┘
                 │  saved in localStorage (frontend/src/auth.ts)
                 ▼
      every API call: Authorization: Bearer eyJ...  ──▶ backend/app/auth.py
                                                         ├─ signature ok? (SUPABASE_JWT_SECRET)
                                                         ├─ not expired? aud = "authenticated"?
                                                         └─ email in ALLOWED_EMAILS?  no → 403
```

A **JWT** (JSON Web Token) is a small signed note: "this is ops@broker.com, valid until 10:30". Supabase signs it with a secret only it and our server know. If anyone changes one letter, the signature no longer matches and we reject it. We never need to call Supabase to check a token: the math is enough.

What stays open without login: `/api/health` (the page needs it to know login is on), `/api/inbox/*` and `/api/integrations/*` (machines, not people; they use their own secrets).

Plain links (document preview, audit packet PDF) cannot send a header, so the page adds `?access_token=...` to them. Only GET requests accept that.

### What you must do

1. **Create a Supabase project** at supabase.com (free tier is fine). Pick a region near your server.
2. **Google provider.** In the Supabase dashboard, open Authentication, then Providers, and enable Google. It asks for a Google OAuth client id and secret: create them in the Google Cloud console (APIs & Services, Credentials, OAuth client ID, type "Web application") and paste the callback URL Supabase shows you (it ends in `/auth/v1/callback`) as the authorized redirect URI.
3. **Redirect URLs.** In Authentication, URL configuration, set the Site URL to your app's address and add the root of every address you use (`http://localhost:8010/`, the deployed URL + `/`). Sign-in always returns to the root, and `site/js/site.js` hands the session on to the app at `/app/`. Supabase only sends users back to listed addresses; any other address falls back to the Site URL (for us, Earshot).
4. **Invite-only.** Put the allowed Google emails in `ALLOWED_EMAILS` (comma-separated). Optionally also turn off new sign-ups in Supabase. Without `ALLOWED_EMAILS`, any Google account that signs in gets in.
5. **Copy the values into `.env`** (and the deploy's environment):

```
SUPABASE_URL=https://<your-project>.supabase.co      # public
SUPABASE_ANON_KEY=<anon / public key>                # public by design: it is in every Supabase web page
SUPABASE_JWT_SECRET=<JWT secret>                     # SECRET: server only, never in the frontend or git
ALLOWED_EMAILS=you@gmail.com,partner@broker.com
```

The URL and anon key are in Project Settings, API. The JWT secret is in the project's JWT settings.

6. Restart the backend. The top bar shows "Sign out" once you are signed in.

**Check this:** our backend checks HS256 tokens signed with the shared JWT secret (Supabase's classic setup). Newer Supabase projects can switch to asymmetric "JWT signing keys" (ES256/RS256 with a public key list). If your project uses those, sign-in will fail with 401 "invalid sign-in token" until the backend learns to check them against the project's public keys (not built yet). Keep the legacy HS256 secret in use for now.

**Switching login off again:** empty `SUPABASE_JWT_SECRET` and restart. If only `SUPABASE_JWT_SECRET` is set (no URL), the API still requires login (fail closed) and the sign-in page says the URL is missing.

### Limits (honest list)

- Tokens last about an hour; the page refreshes them with Supabase's refresh token. If that fails, you see the sign-in page again.
- Tokens in `?access_token=` links can show up in server logs. They expire within the hour, which keeps that risk small.
- Nothing here has been run against a real Supabase project or a real mail provider yet. Tests use tokens made locally with PyJWT and synthetic emails.

---

## Learn this

1. **Shared secret + constant-time compare**: the simplest machine-to-machine auth. `hmac.compare_digest` stops timing attacks.
2. **JWT**: header.payload.signature, base64. Check signature, `exp`, `aud`. Read the claims, never trust them before the check.
3. **Idempotency**: the same email twice must not do the work twice. Remember a unique id (Message-ID) after success.
4. **MIME**: an email is a tree of parts (text, HTML, attachments, inline images). `msg.walk()` visits every part.
5. **OAuth redirect flow**: the app never sees your Google password; Google tells Supabase, Supabase hands the app a token.

Read: RFC 7519 (JSON Web Token), sections 1, 4.1 (claims) and 7.2 (validating); the Python docs for `email.message.EmailMessage` and `email.policy`; jwt.io's "Introduction to JSON Web Tokens"; Supabase docs "Login with Google". Time: about 2 hours.

Check yourself: (1) why does an unset `INBOX_SECRET` answer 503 and not 200? (2) what would break if we marked an email as seen *before* ingesting it and ingest crashed? (3) Tiny exercise: in `test_auth.py`, add a token with no `email` claim and predict what `ALLOWED_EMAILS` does with it.
