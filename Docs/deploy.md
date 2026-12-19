# Deploying on Railway (backend) and Vercel (frontend)

> **Status (2026-12-19):** the kit is built and checked locally, including a real browser end-to-end run (`e2e/run.mjs`). **Nothing has been deployed yet**: no Railway project and no Vercel project exist, and the steps below need your accounts and secrets. The Docker image itself has not been built on this machine (Docker is not installed); Railway builds it in its own cloud.

## Topology

```
Browser ──► Vercel (Next.js, NextAuth + Google sign-in)
               │  Authorization: Bearer <Google ID token>
               ▼
        Railway service "api"  (one container: FastAPI API + worker)   ◄── Railway Postgres (pgvector template)
               │  Streamable HTTP, Authorization: Bearer <MCP_AUTH_TOKEN>
               ▼
        Railway service "mcp"  (github.com/theprachiverse/mcp_server, its own railway.json)
               │
               ▼
        Gmail drafts + Google Docs of the one authorised Google account
```

| Piece | Where | Config in this repo |
|---|---|---|
| Frontend | Vercel, root directory `frontend/` | `frontend/vercel.json` (framework, security headers) |
| API + worker | Railway service built from the repo root | `railway.json`, `deploy/railway/Dockerfile`, `deploy/railway/start.sh`, `.dockerignore` |
| Application state | Railway Postgres **with pgvector** | migrations run on every start (`alembic upgrade head`) |
| Google Docs / Gmail | Railway service from the `mcp_server` repo | its own `railway.json`; see its `docs/deployment-plan.md` |
| LLMs | Groq + Gemini free keys | routed per agent, see below |

The retrieval index (`data/prod_index/`, 47 MB, tier-1 only) is **committed to git on purpose**: Railway builds from the repository, and the image ships the index, so retrieval needs no database. Rebuild it with `cd backend && uv run python -m app.scripts.build_prod_index` and commit the two files.

## Why one container for the API and the worker

`deploy/railway/start.sh` runs `alembic upgrade head`, seeds the Sources page, then starts uvicorn on Railway's `$PORT` and the worker. If either process dies the container exits and Railway restarts it. The API process is started with the LLM keys, Google secret and MCP credentials **removed from its environment** (the app asserts this at startup); only the worker holds them. Resources: measured about 1 GB RAM once the two ONNX models are loaded (index 276 MB), so give the service at least 2 GB.

## Steps

### 1. Postgres with pgvector
The first migration runs `CREATE EXTENSION vector`, so the plain Railway Postgres is **not enough**. Add the **pgvector** database template (Railway template gallery, "Postgres with pgvector"), or any Postgres 15+ with the extension available. Railway's `DATABASE_URL` looks like `postgresql://...`; the app rewrites it to the psycopg driver itself.

### 2. The MCP service (Google Docs and Gmail)
**Free option, no card, verified 2026-12-19: Vercel** (`mcp_server/docs/vercel.md`). It is deployed at `https://mcp-server-roan-theta.vercel.app`; the app's own MCP client created a Google Doc, appended to it and created a Gmail draft through it (the draft was never sent). Use `MCP_MODE=live`, `MCP_URL=https://mcp-server-roan-theta.vercel.app/mcp` and the same `MCP_AUTH_TOKEN` as in Vercel, in the host's secrets, not in git. On Railway instead, follow `mcp_server/docs/deployment-plan.md`: deploy that repo as its own Railway service, run `npm run auth` on your laptop, put the token in `GOOGLE_TOKEN_B64`, and set `MCP_AUTH_TOKEN` (32+ random characters). Note the public URL, e.g. `https://<name>.up.railway.app`. Until it exists run the API with `MCP_MODE=mock`: approvals work and are recorded, but nothing reaches Google.

### 3. The API service
New Railway service from this GitHub repo, **root directory `/`** (Railway reads `railway.json`). Variables:

| Variable | Value |
|---|---|
| `APP_ENV` | `prod` |
| `DATABASE_URL` | reference the Postgres service: `${{Postgres.DATABASE_URL}}` |
| `FRONTEND_ORIGIN` | the Vercel URL, e.g. `https://growwai.vercel.app` (comma-separate more than one) |
| `GOOGLE_CLIENT_ID` | the OAuth client used for sign-in (same value as in Vercel) |
| `ALLOWED_USERS` | `{"you@example.com":"approver","teammate@example.com":"support"}` |
| `GROQ_API_KEY`, `GEMINI_API_KEY` | the free-tier keys |
| `MCP_MODE` | `mock` until step 2 is done, then `live` |
| `MCP_URL` | `https://<mcp-service>.up.railway.app/mcp` (https is enforced in prod) |
| `MCP_AUTH_TOKEN` | the same token as the MCP service |
| `GMAIL_PULSE_TO` | `["recipient@example.com"]` |
| `GMAIL_SEND_ENABLED` | `false` (the app only drafts; `true` lets an approver click Send on a reviewed draft) |
| `GDOC_PULSE_DOC_ID` | leave empty: the first approved doc action creates the document |
| `TZ_NAME`, `WEEKLY_CRON` | `Asia/Kolkata`, `0 9 * * mon` |

Health check: `/health` (set in `railway.json`). Expose a public domain. `LOCAL_DEV_USER` must stay unset (the app refuses to start with it in prod).

### 4. The frontend on Vercel
Import the repo, **root directory `frontend`**. Environment variables (Production):

| Variable | Value |
|---|---|
| `NEXT_PUBLIC_API_URL` | the Railway API URL (no trailing slash) |
| `NEXT_PUBLIC_DEMO_MODE` | `false` |
| `NEXT_PUBLIC_LOCAL_DEV_AUTH` | `false` |
| `NEXTAUTH_URL` | the Vercel production URL |
| `NEXTAUTH_SECRET` | `openssl rand -base64 32` |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | the OAuth web client |

`NEXT_PUBLIC_*` values are baked in at build time: change one and redeploy. In Google Cloud Console add `https://<your-vercel-domain>/api/auth/callback/google` as an authorised redirect URI.

### 5. Check it
1. `https://<api>/health` returns `{"status":"ok"}`.
2. Open the Vercel URL, sign in with an address in `ALLOWED_USERS`, open Queue and Sources (the Sources page lists the featured pages with their last-checked dates).
3. Ask a few questions (Queue, or `POST /questions`), upload a reviews CSV on the Pulse page and run the week.
4. `python -m app.scripts.llm_check` (Railway shell) confirms the model names and keys.

## Plan of record (2026-12-19): frontend on Vercel first, backend decided afterwards

The Next.js frontend needs **no code change** for any backend choice: it only needs `NEXT_PUBLIC_API_URL` (the backend's base URL, baked in at build time). So it can go live first.

**Step 1: Vercel (frontend), now**
1. vercel.com, sign in with GitHub, **Add New, Project**, import `theprachiverse/AIGrowwSupport`, **Root Directory = `frontend`** (Framework: Next.js, detected).
2. Environment variables (Production): `NEXT_PUBLIC_API_URL` = a placeholder such as `https://example.invalid` for now, `NEXT_PUBLIC_DEMO_MODE=false`, `NEXT_PUBLIC_LOCAL_DEV_AUTH=false`, `NEXTAUTH_SECRET` (`openssl rand -base64 32`), `NEXTAUTH_URL` = the Vercel URL it gives you (set after the first deploy, then redeploy), `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` (Google Cloud OAuth web client; redirect URI `https://<vercel-url>/api/auth/callback/google`).
3. Deploy. Until a backend exists the pages load but show a connection error: that is expected.
4. When the backend URL is known: change `NEXT_PUBLIC_API_URL`, **redeploy** (it is read at build time).

**Step 2: backend, still open.** Candidates, all verified locally by the browser suites:
- `streamlit_app/` (Streamlit Community Cloud, free, no card): the same backend code runs in-process with a worker thread and a Streamlit UI that mirrors the Next.js screens. It is a *replacement UI*, not a host for the Next.js frontend. See "Streamlit app" below.
- A host that gives about 1 GB and an always-on process: Railway (paid), Oracle Always Free VM (card), a laptop with a tunnel. The ready kit for Railway is `railway.json` + `deploy/railway/`.
- Streamlit's ASGI mode (`st.App(..., routes=[Mount("/api", fastapi_app)])`, present in Streamlit 1.68) could let one Streamlit Community Cloud app also serve this FastAPI backend to the Vercel frontend. Not built or verified: Community Cloud serves apps behind its own proxy (`/~/+/` inside an iframe), so whether `/api/...` is reachable has to be tested on the real host; the app also sleeps after 12 hours without a visit.

## Streamlit app (`streamlit_app/`)

One process: the FastAPI app is called in-process (same rules, same privacy firewall, same approval hashes), the job worker is a thread, the five screens are Streamlit pages with the same labels, palette and layout as the Next.js app.

- Run locally: `cd backend && uv pip install streamlit` then, from the repo root, `APP_ENV=dev STREAMLIT_LOCAL_DEV_USER=you@example.com uv run --project backend streamlit run streamlit_app/app.py`.
- Community Cloud: main file `streamlit_app/app.py`, Python 3.12, dependencies from `streamlit_app/requirements.txt` (generated from `backend/uv.lock`), secrets as in `streamlit_app/secrets.example.toml`. `.streamlit/config.toml` carries the theme.
- Sign-in is fail-closed: set `ACCESS_CODE_APPROVER` / `ACCESS_CODE_SUPPORT` (a reviewer types the code) and/or a Google `[auth]` table plus `ALLOWED_USERS`. With neither, nothing is shown.
- Storage: SQLite in the temp directory by default (resets when the host restarts the app) or `DATABASE_URL` for a Neon/Supabase Postgres with pgvector.
- Memory: Community Cloud allows about 2.7 GB and throttles past about 690 MB. Measured here over a whole browser run (questions, a weekly run, approvals), the Streamlit process peaked at **1369 MB with the reranker and 919 MB with `RERANK=false`**; neither figure has been checked against the real host. Set `RERANK=false` first if the host complains (retrieval quality on the shipped index: 42/48 either way, MRR 0.806 vs 0.772).
- Google Docs/Gmail: set `MCP_MODE=live`, `MCP_URL` and `MCP_AUTH_TOKEN` in the app's Secrets to use the MCP server on Vercel (see section 2); the Streamlit app only calls it over HTTPS and does not run Node. With `MCP_MODE=mock` an approved action is recorded and nothing is written.
- Checks: `node e2e/streamlit.mjs` drives the Streamlit app in Chrome end to end (live LLM, MCP mocked); `cd backend && uv run pytest ../streamlit_app/tests` runs the sign-in and page tests headlessly.
- Look and feel (2026-12-19 redesign, `Docs/ui-redesign.md`): the UI is a Streamlit-only design system in `streamlit_app/assets/` (navy + cyan, complete light and dark themes with an instant switch) with self-hosted fonts in `streamlit_app/static/fonts/`, so `.streamlit/config.toml` must keep `enableStaticServing = true` and `requirements.txt` pins `streamlit>=1.68,<2`. Not yet checked on the real host: that Community Cloud serves `/app/static/fonts/...` (if not, the app falls back to the system font and still works). `node e2e/streamlit-ui.mjs` checks both themes, the switch, mobile and the dialogs without an LLM.
- Local `.env` note: `GMAIL_SEND_ENABLED=` (empty) makes the backend settings fail to parse; use `false`.

## Free option: Hugging Face Space (backend) + Vercel (frontend) + Neon (database)

Full retrieval quality (reranker on), no card, no Railway. Needs a Hugging Face account that can start a **free CPU Basic Docker Space** (2 vCPU / 16 GB). **Research on 2026-12-19: new free accounts have a cpu-basic quota of 0 and creating a Docker Space fails with HTTP 402 unless the account has a paid plan (PRO, about $9 a month); only some older accounts still work.** Create a blank Docker Space first; if it reports 402 or a quota error, this route is closed for you.

1. **Neon** (neon.tech, free): create a project, copy the connection string (`postgresql://...`). The first migration runs `CREATE EXTENSION vector`, which Neon supports.
2. **Assemble the Space repo:** `cd backend && uv run python ../deploy/assemble_space.py` (writes `dist/space`, about 50 MB; it is the Railway image listening on port 7860).
3. **Create the Space** (huggingface.co/new-space, SDK **Docker**, Blank, CPU basic, public or private). Push `dist/space` to it: `cd dist/space && git init && git lfs install && git add -A && git commit -m init && git remote add space https://huggingface.co/spaces/<user>/<name> && git push space HEAD:main` (log in with an access token that has write permission).
4. **Space settings → Variables and secrets:** the same variables as the Railway table above (`APP_ENV=prod`, `DATABASE_URL`=Neon string, `FRONTEND_ORIGIN`, `GOOGLE_CLIENT_ID`, `ALLOWED_USERS`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `MCP_MODE`, ...). The API URL is `https://<user>-<name>.hf.space`.
5. **Vercel:** as in step 4 above, with `NEXT_PUBLIC_API_URL` set to that URL.
6. A free Space sleeps after 48 hours without traffic and wakes on the next visit (about a minute). Docs/Gmail over MCP need a reachable HTTPS MCP server (`MCP_URL`); until then run with `MCP_MODE=mock`.

## Free hosting: what research and measurement found (2026-12-19)

No host was found that is free, needs no card, stays always on and has the roughly 1 GB the backend needs. Sources are mostly third-party blogs: check each provider's own page.

| Piece | Free route | Verdict |
|---|---|---|
| Frontend | Vercel Hobby (free, personal use, no card reported) | Fine. |
| Database | Neon free (1 GB, 100 compute-hours a month, pauses after 5 idle minutes, no card); Supabase free also pauses after a week idle | Fine; pgvector on free plans not confirmed in sources. |
| Backend | **Render free: asks for a card (confirmed by the owner) and has only 512 MB. Hugging Face: new free accounts cannot start a Docker Space (HTTP 402). Railway: paid. Oracle, Fly.io, Koyeb: card.** | Closed under "no card, no money". |
| Backend | Streamlit Community Cloud (free, no card, up to about 2.7 GB, throttles past about 690 MB, sleeps after 12 h, public GitHub repo) | Only candidate; needs the UI rebuilt in Streamlit. |
| Google Docs/Gmail (MCP) | **Vercel Hobby** (Node function, no card): `mcp_server/docs/vercel.md` | Deployed and verified 2026-12-19. Any host can call it with `MCP_URL` + `MCP_AUTH_TOKEN`. |
| LLM keys | Groq free tier reportedly cut to 10 requests/minute and 100/day from 2026-12-14 (unconfirmed); Gemini Flash-Lite about 500/day; Gemini free content may be used by Google | Fine for a demo, not for sustained use. |

**Measured here** (`E2E_LITE=1 node e2e/run.mjs`: one process, `RERANK=off`, `RUN_WORKER_IN_API=true`): the whole demo (10 questions, weekly run, approvals, explainer) passes, and the process peaks at **863 MB**. With the reranker and two processes it is above 1 GB. The embedding model cannot be dropped (question clustering, explainer reuse and the weekly loop use it), and the weekly pipeline loads scikit-learn and pandas (about 100 MB). So a 512 MB host cannot run the full product. Retrieval quality on the shipped index (48 questions): hybrid + reranker 42/48 (MRR 0.806), hybrid without reranker 42/48 (0.772), BM25 only 40/48 (0.730).

## LLM routing (probed with the real keys, 2026-12-08)

| Agent | First choice | Fallback | Why |
|---|---|---|---|
| orchestrator, theme labels | Groq `openai/gpt-oss-20b` | Gemini | Short structured output, about 0.6 s. |
| reviewer | Groq `openai/gpt-oss-120b` | Gemini | A different model family from the answer writer, so their errors correlate less. |
| rag, confusion, pulse, explainer | Gemini `gemini-3.5-flash-lite` | Groq | Handles tool calls and long context. |

Override anything with `LLM_ROUTES`. Anthropic is never an automatic fallback. The app-trouble reply (login / crash questions) uses no LLM at all.

## Measured locally (CPU, Windows)

| | Value |
|---|---|
| Retrieval bundle on disk | 47 MB (tier 1, float16, gzip); 283 MB for the full local index |
| RAM after loading the index / after the first queries | 276 MB / about 1.0 GB |
| Search latency p50 / p95 | 0.9 s / 1.2 s |
| LLM calls for a typical factual question | 3 (orchestrator, answer, reviewer) |

## Known limits

- **Railway is not free.** Check the current plan; the trial credit covers a demo, a long-running service needs the Hobby plan. A small always-on service is what the weekly scheduler needs (a sleeping worker misses the Monday run; you can always trigger a run from the Pulse page).
- **Google OAuth in Testing mode expires refresh tokens after 7 days** (MCP service): move the consent screen to production, or re-run `npm run auth` weekly.
- **Gemini's free tier may use prompts to improve Google products.** Only text that passed the PII firewall is sent; the questions themselves are still user text. Prefer Groq for user-text agents (already the default) or use a paid key before real traffic.
- Free quotas are small (Groq about 8k tokens/min on the gpt-oss models). A 413 or 429 falls through to the other provider; if both are exhausted the job retries with backoff.
- Vercel preview URLs are different origins: add them to `FRONTEND_ORIGIN` (comma-separated) if you want to sign in from a preview.
- Unverified until the first deploy: the Docker build on Railway, Railway's pgvector template, and Google sign-in from the Vercel domain.
