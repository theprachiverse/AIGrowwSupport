# GrowwAI: Multi-Agent Support & Product Feedback System

A multi-agent system with Agentic RAG for an Indian investment platform. It runs two loops and connects them, behind a human approval gate:

| Loop | Input | Output |
|---|---|---|
| **Response loop** (support) | An investor question about mutual funds, exit loads, KYC, statements | A short, cited, compliance-checked reply draft that a human edits, approves or rejects |
| **Weekly loop** (product) | Play Store reviews for one ISO week | A pulse of at most 250 words (themes, 3 verbatim quotes, 3 action ideas) and a facts-only explainer of at most 6 bullets with 2 official links |
| **The connection** | Both loops | A question asked 5 or more times in a week appears in that week's pulse; a published explainer is searched first when answering questions |

**Nothing is written to Google Docs or Gmail, and nothing is sent, until an approver approves that exact action.**

**Live app:** https://aigrowwsupport-fxhr5d9d5han8fjtykynyq.streamlit.app/ (sign in with an access code; ask the owner for the support or approver code).

**For reviewers:** [`Docs/evals-report.md`](Docs/evals-report.md) (golden dataset, adversarial tests and scores) · [`Docs/source-manifest.md`](Docs/source-manifest.md) (all 2,212 official URLs the answers can cite, from 10 publishers) · [`Docs/demo.md`](Docs/demo.md) (demo script). The access code is given with the submission, not stored in this public repository.

---

## Contents

1. [What is built](#1-what-is-built)
2. [Features, by screen](#2-features-by-screen)
3. [What we added beyond the brief](#3-what-we-added-beyond-the-brief)
4. [How it works](#4-how-it-works)
5. [Tech stack](#5-tech-stack)
6. [Roles and access](#6-roles-and-access)
7. [Deploy it (free, no card)](#7-deploy-it-free-no-card)
8. [Configuration reference](#8-configuration-reference)
9. [Run it locally](#9-run-it-locally)
10. [Tests and checks](#10-tests-and-checks)
11. [Rules the code enforces](#11-rules-the-code-enforces)
12. [Operating notes and known limits](#12-operating-notes-and-known-limits)
13. [Repository layout](#13-repository-layout)
14. [Further reading](#14-further-reading)

---

## 1. What is built

- **A Python backend** (FastAPI, SQLAlchemy, Alembic): agents, retrieval, a privacy firewall, the approval gate, a job queue and scheduler, and MCP clients for Google Docs and Gmail.
- **A Streamlit app** (`streamlit_app/`): the whole product in one free-to-host process. The UI calls the backend code in-process, and a worker thread runs the jobs. This is what is deployed.
- **A Next.js app** (`frontend/`): an alternative UI for the same API, with NextAuth and Google sign-in. Built and tested; it needs a separately hosted backend (see section 7).
- **A separate MCP server** (repo `github.com/theprachiverse/mcp_server`, Node, on Vercel): the only thing that can touch Google Docs and Gmail.
- **A retrieval index** (`data/prod_index/`, 47 MB, committed on purpose) built from official sources, so retrieval needs no database.
- **Evals, end-to-end browser runs and about 570 automated tests.**

## 2. Features, by screen

The app has a sticky top navigation: Support Queue, Weekly Pulse, Approvals, Canonical Explainers, Sources, plus a Light / Dark switch and the signed-in role menu.

### Support Queue
- Ask a question, or let the queue take it. Each question becomes a job: **Orchestrator** (classifies and applies guards) → **Agentic RAG** (searches the official corpus, may search again, checks grounding) → **Reviewer** (checks tone, length, citation, compliance).
- Drafts are at most 3 sentences, facts only, with one citation from an allowlist of official sources and a "last updated" date.
- Advice, scheme comparisons, return calculations and account-specific questions are **refused by deterministic code**, not by a model, so no prompt can override them. "The app does not work / I can't log in" gets a fixed troubleshooting reply with no LLM call.
- A human can edit, approve or reject each draft. The route taken (guard, canonical reuse, corpus search) is visible.
- Questions are clustered by topic and scheme (cosine 0.85) so repeated questions are counted.

### Weekly Pulse
- Pick the year and week to run (the "Reporting period" picker only chooses which finished week you are viewing). The app reads that week's **public Play Store reviews** (no CSV, no upload), redacts personal data, and runs a resumable 10-step pipeline: ingest, filter, embed, cluster, label themes, pick verbatim quotes, write the pulse, write the explainer, validate, draft the actions.
- Output: up to 5 themes (low-rated reviews become pain themes, praise is one theme, ranking is pain-weighted), 3 real quotes, 3 action ideas, at most 250 words; an explainer of at most 6 bullets with 2 official links. An independent validator checks every limit.
- **Run bar:** **Run weekly loop** for the chosen week, or create a **New revision** (approver only; the dialog warns about model quota and the four new approval items).
- **Weeks at a glance:** a bar chart across recent analysed weeks (share of reviews about issues, average rating, top issue).
- **What changed this week (Week-over-Week):** compares the chosen week with an earlier one (default: the previous). Shows growing and declining themes with points and review counts, and clear "data not available" states with a "Prepare week N" shortcut. Theme names are reworded every week, so matching uses name meaning, not exact text; a theme with no confident match is shown as "no confident match", never "new".
- **Recurring questions:** the number of repeated support questions that week, linked from the support loop.
- **Trace dialog:** open the real reviews behind any theme.

### Approvals
- Every external write is a **pending action** with an exact payload preview, validators (HTML is inert, no PII, word limit, reference marker) and a payload hash.
- Approving binds a person to **one action and one hash**. If the content changes afterwards, the approval is void and the executor refuses to run it.
- Actions: append the pulse to a Google Doc, append an explainer, create a Gmail draft of the pulse, publish a canonical explainer, and **send** a reviewed draft.
- **Send Pulse Email:** only after a draft exists and is executed, and only if sending is enabled. The approver clicks **Send Pulse Email…**, sees a confirmation dialog, and can **remove the default recipient and add their own** (1 to 5 addresses) before confirming. Nothing is ever sent automatically.
- Unknown outcomes (a write that may or may not have happened) go to `needs_verification` and are never retried blindly.

### Canonical Explainers
Facts-only explainers produced by the weekly loop. Approving one publishes it; the response loop then searches published explainers first. "Inspect sources" shows the saved bullets and their official links.

### Sources
The official sources the system may cite.

## 3. What we added beyond the brief

The brief asked for the two loops, the approval gate and the MCP writes. These were added on top:

| Addition | Why it matters |
|---|---|
| **Streamlit app hosted free with no card**, in-process backend and worker | The instructor can open one link on their own laptop. No server to run. |
| **Access-code sign-in** (support and approver roles) plus optional Google sign-in | A reviewer needs no Google account. Roles gate every endpoint. |
| **Top navigation and a full light/dark design system**, with fixes for browser autofill and dark-mode dialogs | Readable and consistent in both themes; mobile layout checked. |
| **Week-over-Week comparison** with a week picker, honest "not available" states and low-volume warnings | Turns a weekly snapshot into a trend. |
| **"Weeks at a glance" chart** at the top of the Weekly Pulse | Visual data first, in one look. |
| **Revisions ("New revision") and a resumable pipeline** | Re-run a week without losing finished steps; resume after a failure. |
| **Rate-limit handling**: when every free model is rate limited the run stops as `needs_attention` with a clear message, finished steps kept, instead of failing | The free tiers run out; the app says so and resumes later. |
| **Per-agent model routing with fallback** across Groq and Gemini, a rate limiter and cooldowns | Works on free quotas; Anthropic is opt-in only. |
| **Real-review trace** behind every theme | Every claim in a pulse can be checked against source reviews. |
| **Repeated-question link** between the loops | Support demand shows up in the product pulse. |
| **HTML email** (inert, no scripts) rendered from the pulse, with a "rendered" preview in Approvals | A readable email, checked before it can be sent. |
| **In-app send with confirmation and editable recipients**, hash-bound, audit-logged with masked addresses, optional `GMAIL_ALLOWED_DOMAINS` | The approver controls who receives the email; the exact list is part of what was approved. |
| **Privacy firewall**: PAN, Aadhaar, phone, account and OTP are redacted at the edge and scanned again before any model call or storage | Nothing personal is stored, logged or sent to a model. |
| **Evals and a requirements map** (`Docs/requirements_coverage.md`, `Docs/evals.md`) | Each requirement maps to a test. |
| **Migrations that run themselves** on start (Alembic) | Deploying a new version needs no manual database step. |

## 4. How it works

```
 Investor question ──► Orchestrator ──► Agentic RAG ──► Reviewer ──► draft ──► human edits / approves
                        (guards first)   (BM25 + bge-small    (cited, short,
                                          + RRF + rerank)      compliant)

 Play Store reviews ─► redact ─► embed ─► cluster ─► label ─► quotes ─► pulse + explainer ─► validator
                                                                              │
                                              pending actions (Doc, Gmail draft, explainer)
                                                                              │
                              approver approves ONE action, bound to its payload hash
                                                                              │
                         worker re-hashes ─► MCP server (Vercel) ─► Google Docs / Gmail
```

- **Guards before models.** Refusals and the troubleshooting reply are deterministic code (`app/scope/`).
- **Retrieval.** Sparse BM25 and `bge-small-en-v1.5` embeddings, fused with reciprocal rank fusion, then a cross-encoder rerank, one hit per URL. 42 of 48 evaluation questions are answered correctly on the shipped tier-1 index.
- **Approval gate.** `approve()` takes one action id. A conditional update only matches an `awaiting_approval` row whose hash is the one the approver saw, so a stale page, a double click or an edit after display cannot be approved. The executor claims the action and re-hashes before writing.
- **Recipients.** Stored in `pending_actions.recipients` (JSON, migration 0004), validated by one function (`clean_recipients`), included in the hash, masked in the audit log. `NULL` means the `GMAIL_PULSE_TO` setting.
- **Weekly runs** are resumable: each step is saved, a failed or rate-limited run continues from the last finished step.

## 5. Tech stack

| Area | Tech |
|---|---|
| Language and tooling | Python 3.12, `uv`, `ruff`, `mypy`, `pytest` |
| API and jobs | FastAPI, Uvicorn, Pydantic v2, APScheduler (advisory-lock leadership on Postgres), a Postgres-backed job queue with atomic claim and backoff |
| Database | SQLAlchemy 2, Alembic, PostgreSQL 15+ with pgvector (SQLite works for local runs and tests) |
| LLMs | Groq (`openai/gpt-oss-20b` for routing and theme labels, `openai/gpt-oss-120b` for review) and Gemini (flash-lite) with per-agent routing, structured output, one repair turn; Anthropic opt-in |
| Retrieval and ML | `fastembed` (`bge-small-en-v1.5`, ONNX), BM25, RRF, cross-encoder rerank, scikit-learn (k-means clustering) |
| Data | `google-play-scraper`, `pypdf`, `selectolax`, `pysbd` |
| Integrations | Model Context Protocol (`mcp`) client over HTTPS to a Node server (Google Docs and Gmail) |
| UI | Streamlit 1.68 (custom CSS design system, self-hosted fonts), alternative Next.js 14 + NextAuth |
| Hosting | Streamlit Community Cloud (app), Vercel (MCP server), Neon (free serverless Postgres with pgvector, the data store) |
| Tests | pytest, Playwright (Chrome) end-to-end runs, assembled-system evals |

### Under the hood: what Neon is used for

The deployed app keeps all of its data in one Neon Postgres database (the `DATABASE_URL` secret). Neon is only the database: the app, the worker thread and the embedding model run inside the Streamlit process. What lives in it:

- **Reviews and weekly runs:** the Play Store reviews, each weekly run with its saved steps, the themes, confusions and the Weekly Pulse with its quotes. Because every week is kept, Week-over-Week and the "Weeks at a glance" chart can compare any two weeks.
- **Approvals and the audit trail:** the pending actions (hash-bound, so an approval only counts for the exact text the approver saw), their recipients, and the audit log.
- **Support Queue:** questions, grouped question clusters, AI drafts with their versions, the claims and sources behind each answer, reviewer flags, and the canonical explainers.
- **Retrieval index:** the official-source chunks, stored with 384-dimension embeddings in a pgvector column (`vector(384)`) next to full-text search, which is what hybrid retrieval reads.
- **Job queue and traces:** the background jobs (atomic claim, backoff) and the per-agent traces and model-usage counts.

Without `DATABASE_URL` the app falls back to a SQLite file on the host that is wiped whenever the app restarts, which would lose all of the above. Neon's free tier needs no card.

## 6. Roles and access

| Role | Can |
|---|---|
| **support** | Ask and answer questions, run a weekly loop, read the Weekly Pulse, approvals and sources |
| **approver** | Everything a supporter can, plus approve, reject and send actions, and create a **New revision** of a week |

The Streamlit app signs people in with **access codes** (`ACCESS_CODE_APPROVER`, `ACCESS_CODE_SUPPORT`) set in the app's Secrets. Give a reviewer the code for the role they need. Google sign-in is optional (`ALLOWED_USERS`).

## 7. Deploy it (free, no card)

### Streamlit Community Cloud (the app)
1. The repository must be public on GitHub.
2. On https://share.streamlit.io create an app: repository `theprachiverse/AIGrowwSupport`, branch `main`, main file `streamlit_app/app.py`, Python 3.12. Dependencies come from `streamlit_app/requirements.txt`.
3. **Settings → Secrets**: paste the values from `streamlit_app/secrets.example.toml` and fill them in (see section 8). Never commit real values.
4. Deploy. Every push to `main` redeploys automatically.

**After each push:** wait about 2 minutes for the new code to be pulled, then press **Reboot app** on the Streamlit dashboard. Streamlit keeps the old backend modules in memory, so new backend endpoints appear only after a reboot. Rebooting before the pull finishes gives a mixed old and new state.

### Database
Without `DATABASE_URL` the app uses a SQLite file that **resets whenever the app restarts**, so pulses, approvals and Week-over-Week history are lost. For anything you want to keep, create a free Postgres with the `vector` extension (Neon works, and is what the deployed app uses; see [Under the hood](#under-the-hood-what-neon-is-used-for)), set `DATABASE_URL` in Secrets, and the migrations run on start.

### Weekly pulse on a schedule (GitHub Actions)
The free Streamlit host sleeps, so the in-app scheduler never fires there. `.github/workflows/weekly-pulse.yml` runs `python -m app.scripts.run_weekly` every **Monday 09:00 IST** (03:30 UTC) against the same Neon database, for the week that just ended. The pulse then shows as **Awaiting approval** on the Weekly Pulse page. It creates pending actions only: nothing is sent or written to Google until an approver approves.

1. In the repository go to **Settings → Secrets and variables → Actions** and add `DATABASE_URL` (the Neon string from the Streamlit Secrets) and `GROQ_API_KEY` and/or `GEMINI_API_KEY`.
2. Test it once: **Actions → Weekly pulse → Run workflow** (leave year and week empty, or give both).
3. Tuesday and Wednesday run the same job again. A finished week is left alone; a week that stopped on a free-quota limit resumes at its last finished step. A run that needs attention exits red, so GitHub emails the owner.

Run it by hand: `cd backend && uv run python -m app.scripts.run_weekly --year 2026 --week 51` (exit 0 done, 2 needs attention, 1 failed). GitHub pauses scheduled workflows after 60 days without repository activity.

### Google Docs and Gmail (the MCP server)
Deploy `github.com/theprachiverse/mcp_server` on Vercel (its `docs/vercel.md`). Then set in the app's Secrets:

```toml
MCP_MODE = "live"
MCP_URL = "https://<your-mcp>.vercel.app/mcp"
MCP_AUTH_TOKEN = "<same token as in the MCP project, 32+ characters>"
GMAIL_PULSE_TO = ["recipient@example.com"]
```

With `MCP_MODE = "mock"` approvals work and are recorded, but nothing reaches Google.

### Turning on in-app sending
Sending is **off by default**. To let an approver send a reviewed draft, set `GMAIL_SEND_ENABLED = "true"` in Secrets and reboot. The approver then approves the Gmail draft action, waits for it to run, and clicks **Send Pulse Email…**. Optionally set `GMAIL_ALLOWED_DOMAINS = ["yourcompany.com"]` to restrict typed recipients.

### Other hosts
`railway.json`, `deploy/railway/` and `Docs/deploy.md` describe a Railway API + worker with a Vercel Next.js frontend. It needs a paid or card-verified host for the backend, so it is not what is deployed.

## 8. Configuration reference

Set as environment variables or, on Streamlit, in Secrets. Full list in `.env.example` and `streamlit_app/secrets.example.toml`.

| Variable | Purpose |
|---|---|
| `ACCESS_CODE_APPROVER`, `ACCESS_CODE_SUPPORT` | Sign-in codes for the two roles (Streamlit) |
| `ALLOWED_USERS` | JSON map of email → role, for Google sign-in |
| `GROQ_API_KEY`, `GEMINI_API_KEY` | Free-tier model keys |
| `DATABASE_URL` | Postgres (pgvector) or SQLite |
| `RERANK` | `false` saves about 380 MB RAM for slightly lower ranking quality |
| `MCP_MODE`, `MCP_URL`, `MCP_AUTH_TOKEN` | `mock` or `live` Google writes (https and a 32+ character token enforced in prod) |
| `GMAIL_PULSE_TO` | Default recipient list for the pulse email |
| `GMAIL_SEND_ENABLED` | `true` lets an approver send a reviewed draft (default `false`) |
| `GMAIL_ALLOWED_DOMAINS` | Optional list; typed recipients must be on one of these domains |
| `GDOC_PULSE_DOC_ID`, `GDOC_PULSE_TITLE` | Target doc; empty means the first approved doc action creates it |
| `PLAY_STORE_FETCH` | `true` (default on Streamlit) reads reviews from the public Play Store page |
| `TZ_NAME`, `WEEKLY_CRON` | Scheduler (`Asia/Kolkata`, `0 9 * * mon`) |
| `LLM_PROVIDER`, `LLM_ROUTES`, `GROQ_MODEL`, `GEMINI_MODEL` | Model routing overrides |
| `GW_HOT_RELOAD` | Developer-only; leave unset in production (it leaks memory) |

## 9. Run it locally

```bash
cp .env.example .env     # add GROQ_API_KEY / GEMINI_API_KEY; set LOCAL_DEV_USER=you@example.com for no-login dev
```

**Streamlit app (recommended):**
```bash
APP_ENV=dev STREAMLIT_LOCAL_DEV_USER=you@example.com MCP_MODE=mock \
  uv run --project backend streamlit run streamlit_app/app.py
```

**API + worker + Next.js:**
```bash
docker compose up --build            # Postgres + API + worker   (or: make db && make api && make worker)
cd frontend && cp ../.env.example .env.local
npm ci && npm run dev                # http://localhost:3000
```

On Windows run Python only through `uv run` (bare `python` is a Store stub). Without Docker the backend runs on SQLite (`DATABASE_URL=sqlite:///local.db`).

## 10. Tests and checks

```bash
# backend: lint, types, tests
cd backend
GMAIL_SEND_ENABLED=false GDOC_PULSE_DOC_ID= uv run ruff check app tests
uv run mypy app
GMAIL_SEND_ENABLED=false GDOC_PULSE_DOC_ID= uv run pytest -q tests      # 508 passed, 2 documented xfails

# Streamlit app
cd streamlit_app && uv run --project ../backend pytest -q tests         # 61 passed

make eval                                  # assembled-system evals -> Docs/evals.md
node e2e/streamlit-ui.mjs                  # headless Chrome: both themes, nav, dialogs (no LLM spend)
node e2e/streamlit.mjs                     # full Streamlit run (uses live LLM quota; MCP mocked)
cd frontend && npm run typecheck && npm run lint && npm test && npm run build
```

## 11. Rules the code enforces

- **Official sources only**: one citation per answer, from an allowlist.
- **Facts only, no advice**: at most 3 sentences per draft; advice, comparison and return-maths requests are refused by deterministic guards.
- **No personal data** stored, logged or sent to a model: redacted at the edge and scanned again before any outbound call and before any JSON is stored.
- **Nothing is written or sent without approval of that exact action**: one action, one hash; editing the content or the recipient list afterwards voids the approval.
- **Sending is opt-in** (`GMAIL_SEND_ENABLED`) and always a second, deliberate click.
- **Secrets never reach the API process** in the split deployment (only the worker holds model keys and MCP credentials; the app asserts this at startup).

## 12. Operating notes and known limits

- **Free model quotas are the main operational risk.** Gemini's daily quota and Groq's per-day request limits run out during heavy use. The app then reports `needs_attention` and you can re-run the week later; finished steps are kept. Avoid pressing **New revision** repeatedly.
- **The Google Doc is plain text** with one heading per entry. Richer formatting or images need changes in the separate MCP server.
- **Memory:** Streamlit Community Cloud throttles past about 690 MB and stops at about 1 GB on the free tier. Keep `RERANK=false` if the app is reported as over its limits.
- **No HDFC scheme pages in the corpus** (the site blocked collection); Franklin Templeton and ICICI Prudential are JavaScript-only pages and were not indexed.
- **Canonical explainer reuse** shows 0% until an approver publishes an explainer.
- The free host **sleeps after about 12 hours** without a visit; the first load afterwards is slow.
- Known retrieval misses: 3 of 48 evaluation questions (SEBI SCORES, SEBI scheme categories, stamp duty on purchases).

## 13. Repository layout

| Path | What |
|---|---|
| `backend/app/agents/`, `pipelines/` | Orchestrator, Agentic RAG, Reviewer; response loop, weekly loop, repeated-question link |
| `backend/app/pipelines/weekly/` | Ingest, clustering, Week-over-Week comparison |
| `backend/app/approvals/` | Approval gate, hashing, email HTML, executor |
| `backend/app/scope/`, `privacy/` | Deterministic guards, templates, validators; the privacy firewall |
| `backend/app/retrieval/`, `llm/` | Search and rerank; provider routing, rate limits, structured output |
| `backend/app/mcp_clients/` | Google Docs and Gmail over MCP |
| `backend/app/api/` | FastAPI routes (questions, weekly, actions, explainers, sources, admin) |
| `backend/app/db/` | Models and Alembic migrations (0001 to 0004) |
| `streamlit_app/` | The deployed UI: `app.py`, `views/`, `assets/gw.css`, `core.py` (in-process API and worker) |
| `frontend/` | Next.js 14 alternative UI |
| `data/prod_index/` | The 47 MB tier-1 retrieval bundle shipped with the app |
| `scripts/collect`, `scripts/ml` | Robots-aware corpus collectors; index build and retrieval experiments |
| `evals/`, `e2e/` | Assembled-system evals; real-browser end-to-end runs |
| `deploy/railway/`, `railway.json` | Railway image and start script |
| `Docs/` | Design documents |

## 14. Further reading

`Docs/evals-report.md` (golden dataset and adversarial results), `Docs/source-manifest.md` (every citable URL), `Docs/problemStatement.md` (the brief), `Docs/architecture.md`, `Docs/implementation.md`, `Docs/requirements_coverage.md` (every requirement mapped to a test), `Docs/status.md` (what is built and verified), `Docs/evals.md` (generated), `Docs/deploy.md`, `Docs/ui-redesign.md`, `Docs/edgeCase.md`, `Docs/research.md`.
