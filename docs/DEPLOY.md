# Deploying Continuity

Nothing is deployed yet. This file explains the three pieces (Docker, Render, CI) and how to go live when you decide to.

## The three pieces

```
  your laptop                 GitHub                          Render
  ───────────                 ──────                          ──────
  git push ──────────────▶  repo (PUBLIC)
                             │
                             ├─▶ CI (.github/workflows/ci.yml)
                             │     backend:  ruff + pytest + secret scan
                             │     frontend: tsc + vite build
                             │     docker:   docker build (no push)
                             │
                             └─▶ Render reads render.yaml ──▶ builds the Dockerfile
                                                              runs ONE container:
                                                                uvicorn :$PORT
                                                                 ├─ /api/...  FastAPI
                                                                 └─ /         React app (backend/static)
                                                              disk at /data ─▶ continuity.db
```

- **Docker** packs the app and everything it needs into one "image", so it runs the same on your laptop and on a server. `Dockerfile` has two stages. A Node stage builds the React app into `backend/static/`. A Python stage installs the backend with `uv`, copies in the built app, and starts `uvicorn` as a normal (non-root) user.
- **Render** is a hosting company. `render.yaml` is a "blueprint" that tells it what to create: one web service built from the Dockerfile, a health check at `/api/health`, a disk for the database, and the list of settings (env vars).
- **CI** (Continuous Integration) is GitHub running checks on every push and pull request to `main`. A red X means don't deploy. CI never gets your keys, so every test has to pass without them.

## Where the data lives

The SQLite database (`continuity.db`) and `router_stats.json` live in one folder:

| Where | Folder |
| --- | --- |
| Your laptop (default) | `backend/data/` |
| Docker / Render | `/data`, set by `CONTINUITY_DATA_DIR=/data` |

`CONTINUITY_DATA_DIR` is read in `backend/app/config.py` (`data_dir()`). A container's own files are wiped on every deploy or restart, so on Render `/data` must be a **persistent disk**, or the loads disappear.

## Try the image on your laptop first (free)

```bash
docker build -t continuity .
docker run --rm -p 8000:8000 -v continuity-data:/data continuity
# open http://localhost:8000/app/ (/ is the marketing site), click "reset demo", or:
curl http://localhost:8000/api/health
```

The `-v continuity-data:/data` part keeps the database in a Docker volume between runs. Your `.env` is NOT copied into the image (see `.dockerignore`). To try a key locally, pass it with `-e LLM_API_KEY=...` or `--env-file .env`. Think first: that turns paid calls on.

## Deploy on Render, step by step

1. **Run the checklist below.** The repo is public.
2. Sign in at render.com with GitHub and allow Render to see the `continuity` repo.
3. Dashboard → **New → Blueprint** → choose the repo. Render finds `render.yaml` and shows one web service, `continuity`, with a disk.
4. **Choose an instance type.** `render.yaml` leaves this open on purpose, and it's your decision:
   - A **paid** instance type supports the disk, so your data survives deploys.
   - The **free** type does not support disks. To use it, delete the `disk:` block in `render.yaml`. The demo still works, but data resets on every restart, and free services go to sleep when idle (the first visit after that is slow).
5. **Fill in the env vars.** Render asks for each `sync: false` value (the names match `.env.example`). Leave any blank: each feature stays off until its values are set.
   - `LLM_API_KEY`, `LLM_MODEL`: only for LLM features. Read "Spending cap" first.
   - `TYPESAFE_API_KEY`: Jev scope classifier.
   - `CONTINUITY_PUBLIC_URL`: this service's own https URL, e.g. `https://continuity-xxxx.onrender.com`. You only know it after the first deploy, so fill it in then. Phone calls and the Earshot handoff need it.
   - `EARSHOT_URL`, `HANDOFF_SECRET`: "Call with Earshot" (`docs/EARSHOT_HANDOFF.md`).
   - `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`, plus optional `PHONE_DISCLOSURE`, `TWILIO_VOICE`: phone calls (`docs/PHONE.md`). Each real call costs Twilio money.
   - `INBOX_SECRET`: the email inbox (`docs/LOGIN_AND_INBOX.md`).
   - `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET`, `ALLOWED_EMAILS`: invite-only Google login (`docs/LOGIN_AND_INBOX.md`). **Strongly recommended on a public URL.**
   - Already filled in with safe values: `CONTINUITY_DATA_DIR=/data`, `EXTRACT_MODE=rules` (free), `LLM_MAX_COST_USD=1.0`. The paid switches `CALL_BRAIN=llm` and `VLM_ENABLED=1` aren't listed, so they stay off unless you add them by hand.
6. Click **Apply**. The first build takes a few minutes. When it's done, open the URL: `/api/health` should return JSON, and `/` shows the app.
7. `autoDeploy` is `false`, so new pushes don't go live on their own. Deploy with **Manual Deploy → Deploy latest commit**. Once you trust CI, you can set `autoDeploy: true`.
8. *(Optional)* **Custom domain**: service → Settings → Custom Domains → add it, then create the DNS record Render shows you at your domain registrar.

## Costs to expect

- Render has a free instance type plus several paid ones billed monthly, and disks are billed separately by size. Prices change, so **check render.com/pricing yourself** before you choose. The numbers aren't written here on purpose.
- LLM calls (OpenRouter) cost money only if `LLM_API_KEY` is set **and** a paid switch is on: `EXTRACT_MODE=rules+llm`, `CALL_BRAIN=llm` or `VLM_ENABLED=1`. With none of them, the app runs fully free (rules, local OCR, keyword call agent).

## Spending cap on the LLM key

Use two locks:

1. **In the app**: `LLM_MAX_COST_USD` (default 2.0, `render.yaml` sets 1.0). Every LLM call goes through one cost meter (`backend/app/extraction/clients.py`, `meter()`), and calls stop once the meter reaches the cap. The meter lives in memory, so it **resets when the service restarts or redeploys**. It's a seatbelt, not a budget.
2. **At the provider** (this is the real limit): in OpenRouter, create a separate key just for Render and give it a credit limit. Then a bug, or a stranger, can't spend more than that.

Important: login is **off** unless `SUPABASE_JWT_SECRET` is set. With login off, anyone with the URL can upload files and start actions, including paid ones. Turn on login (with `ALLOWED_EMAILS`) before you set any paid key on a public deploy, or keep the paid switches off and use a key with a very small credit limit.

## Rollback

- Render → your service → **Events** (or Deploys) → pick an earlier successful deploy → **Rollback**. The disk and its data stay as they are.
- In code: `git revert <bad commit>`, push, then deploy again.
- A bad env var: change it under **Environment** and save. Render restarts the service.

## Before you deploy (checklist)

The GitHub repo is **PUBLIC**. Everything committed, and everything in the git history, can be read by anyone.

- [ ] `cd backend && uv run python scripts/check_secrets.py` prints `0 problem(s)`. It looks through every tracked file for things like `sk-...` keys, `Bearer` tokens, long hex keys, JWTs, filled-in `*_API_KEY=` / `*_SECRET=` lines, and files such as `.env`, `*.db` and `private_docs/`. It prints only file and line, never the value. CI runs it on every push.
- [ ] `git status` shows no `.env`, no `*.db`, no real broker documents (rate cons, BOLs, PODs with real names). Only synthetic samples belong in the repo.
- [ ] The scan only checks the *current* files. If a real key was ever committed, even once and later deleted, it's still in the git history. **Revoke that key at the provider and make a new one.** Rewriting history doesn't help after a push.
- [ ] CI is green on the commit you're deploying.
- [ ] `docker build -t continuity .` works on your laptop, and `/api/health` answers.
- [ ] You chose a Render instance type (paid + disk, or free without the disk) and you've checked the current price.
- [ ] The OpenRouter key for Render has its own credit limit, and the paid switches are off unless you mean them to be on.
- [ ] Login is on (`SUPABASE_JWT_SECRET` + `ALLOWED_EMAILS`), or no paid key is set.
