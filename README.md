# Groww Multi-Agent Support & Product Feedback System

A multi-agent system with Agentic RAG that runs two loops for an Indian investment platform and connects them:

- **Response loop** (support): investor questions about mutual funds, exit loads and KYC become short, cited, compliance-checked reply drafts. Orchestrator → Agentic RAG → Reviewer. Advice, comparisons, return maths and account-specific questions are refused by deterministic guards that no model can override; "the app does not work / I can't log in" gets a fixed troubleshooting reply with no LLM call.
- **Weekly loop** (product): Play Store reviews become at most five themes, a pulse (at most 250 words, three verbatim quotes, three action ideas) and a facts-only explainer (at most six bullets, two official links).
- **The connection:** a question asked five or more times in a week surfaces in that week's pulse, and a published explainer is searched first by the response loop (visible as the "Canonical reuse" route).
- **Human gate:** nothing is written to Google Docs or Gmail, or sent, without an approver approving that exact action (hash-bound). The app only creates Gmail drafts unless sending is explicitly enabled.

Design documents are in `Docs/`: `problemStatement.md` (the brief), `architecture.md`, `implementation.md`, `requirements_coverage.md` (every requirement mapped to a test), `status.md` (what is built and verified), `evals.md` (generated), `deploy.md`.

## Layout

| Path | What |
|---|---|
| `backend/` | FastAPI API, worker, agents, retrieval, privacy firewall, approvals, MCP clients (Python 3.12, `uv`) |
| `frontend/` | Next.js 14 app: Queue, Weekly Pulse, Sources, Approvals, Explainers (NextAuth + Google sign-in) |
| `data/prod_index/` | the 47 MB tier-1 retrieval bundle shipped in the image (committed on purpose) |
| `scripts/collect`, `scripts/ml` | robots-aware corpus collectors; index build, retrieval and embedding experiments |
| `evals/` | assembled-system evaluations (`make eval`) |
| `e2e/` | real-browser, full-stack end-to-end run (`node e2e/run.mjs`) |
| `deploy/railway/`, `railway.json` | Railway image and start script (API + worker) |
| `streamlit_app/` | A Streamlit version of the whole app (same backend code in-process, worker thread, screens mirroring the Next.js UI) for free hosting on Streamlit Community Cloud |

## Run it locally

```bash
cp .env.example .env            # add GROQ_API_KEY / GEMINI_API_KEY; set LOCAL_DEV_USER=you@example.com for no-login dev
docker compose up --build       # Postgres + API + worker   (or: make db && make api && make worker)
cd frontend && cp ../.env.example .env.local   # keep the NEXT_PUBLIC_*, NEXTAUTH_*, GOOGLE_* lines
npm ci && npm run dev           # http://localhost:3000
```

Without Docker, the backend also runs on SQLite (set `DATABASE_URL=sqlite:///local.db`); see `e2e/run.mjs` for the exact setup.

## Checks

```bash
make check                      # ruff + mypy + backend tests
make eval                       # assembled-system evals -> Docs/evals.md
cd frontend && npm run typecheck && npm run lint && npm test && npm run build
node e2e/run.mjs                # builds the frontend, starts API + worker + web, drives Chrome (needs LLM keys; MCP is mocked)
```

## Deploy

Railway (API + worker, Postgres with pgvector, and the Google MCP service) and Vercel (frontend). Step by step, with every variable: `Docs/deploy.md`.

## Rules the code enforces

Official sources only (one citation per answer, from an allowlist); facts only, no advice; at most 3 sentences per draft; no personal data stored, logged or sent to a model (PAN, Aadhaar, phone, account, OTP are redacted at the edge and scanned again before any outbound call); nothing written without approval of that action.
