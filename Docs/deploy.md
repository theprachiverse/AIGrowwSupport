# Deploying on free resources

> **Status:** the kit is built and the pieces are measured locally. Nothing has been deployed yet: no Space, no Neon database, no Vercel project exists, and the PostgreSQL migration path has still never run against a real PostgreSQL.

## Topology

| Piece | Where (free) | Why |
|---|---|---|
| Frontend (Next.js) | Vercel Hobby | Static + serverless, no cost, Google sign-in via NextAuth. |
| API + worker (one container) | Hugging Face Space, Docker SDK, CPU basic | **16 GB RAM, 2 vCPU free.** The ML stack needs about 1 GB at runtime (measured: 276 MB index + 750 MB for the two ONNX models), which rules out 256-512 MB hosts such as Render or Fly free. |
| Application state | Neon Postgres free (0.5 GB) | Holds drafts, runs, jobs, audit. Retrieval does **not** use it (the index ships in the image), so pgvector size is not a constraint. |
| LLMs | Groq + Gemini free keys | Routed per agent, see below. |

## Measured on this machine (CPU, Windows)

| | Before | After |
|---|---|---|
| Retrieval index on disk (what the image ships) | 283 MB (`data/index`, all tiers) | **47 MB** (`data/prod_index`, tier 1, float16, gzip) |
| RAM after loading the index | 637 MB | **276 MB** |
| RAM after the first queries (models loaded) | 2.3 GB | **1.0 GB** |
| Search latency, p50 / p95 | 2.8 s / 7.8 s | **0.9 s / 1.2 s** |
| BM25 per query | 150 ms | 3 ms (scores identical to `rank_bm25`, max diff 7e-6) |
| LLM calls for a typical factual question | 3-8 | **3** (orchestrator, answer, reviewer) |
| Retrieval quality (48 questions, tier 1) | hit@5 42/48, MRR 0.826 | hit@5 42/48, **MRR 0.825** |

The cross-encoder budget (20 candidates x 600 characters) was chosen by sweep: it matches the 40 x 1200 baseline on this eval at 2.4x lower latency. Without the cross-encoder MRR is 0.78 and lenient recall is still 48/48.

Note: the earlier "46/48" figure in `status.md` included tier-2 Groww pages, which the answer agent never uses. The production number is 42/48 strict (most of the 6 "misses" retrieve topically right pages whose URL lacks the keyword).

## LLM routing (probed with the real keys, 2026-12-08)

| Agent | First choice | Fallback | Why |
|---|---|---|---|
| orchestrator, theme labels | Groq `openai/gpt-oss-20b` | Gemini | Short structured output, about 0.6 s. |
| reviewer | Groq `openai/gpt-oss-120b` | Gemini | A different model family from the answer writer, so their errors correlate less. |
| rag, confusion, pulse, explainer | Gemini `gemini-3.5-flash-lite` | Groq | Handles tool calls and long context; about 1.7 s for a tool round trip. |

Probe findings: `gemini-2.5-flash` and `-flash-lite` are **retired for new keys**; `gemini-3.5-flash` stalled in the probe; `gemini-flash-latest` returned 503; `gemini-3.1-flash-lite` worked but was about 6 s per call. Override anything with `LLM_ROUTES`. Anthropic is never an automatic fallback (it is the expensive one); opt in per agent.

Quota protection: `GEMINI_RPM` / `GROQ_RPM` limit requests per minute (the client waits instead of provoking 429s), a provider whose quota resets in more than 20 s is skipped for that long, and the first prompt already carries the best chunks so most answers need no tool round trips.

## Steps

1. Build the bundle: `cd backend && uv run python -m app.scripts.build_prod_index`
2. Assemble the Space repo: `python deploy/assemble_space.py` (writes `dist/space`, 48 MB)
3. Create a Space (Docker SDK), `git lfs track "*.npy" "*.gz"`, push `dist/space`.
4. Space secrets: `DATABASE_URL` (Neon, `postgresql+psycopg://...?sslmode=require`), `GROQ_API_KEY`, `GEMINI_API_KEY`, `GOOGLE_CLIENT_ID`, `ALLOWED_USERS`, `FRONTEND_ORIGIN` (the Vercel URL), `APP_ENV=prod`, `MCP_MODE=mock` until the MCP servers exist.
5. Vercel: root `frontend/`, env `NEXT_PUBLIC_API_URL` (the Space URL), `NEXT_PUBLIC_DEMO_MODE=false`, `NEXTAUTH_URL`, `NEXTAUTH_SECRET`, `GOOGLE_CLIENT_ID/SECRET`.
6. After first boot run `python -m app.scripts.llm_check` in the Space (or locally) to confirm model names.

`start.sh` runs the API and the worker in one container and strips LLM and Google credentials from the API process only (the app asserts this).

## Known limits of the free tier

- **Spaces sleep after about 48 h without traffic**; a sleeping worker misses the Monday scheduler. Trigger the weekly run manually from the Pulse page, or ping the Space from a free uptime monitor.
- **Neon scales to zero**: the first query after idle waits a few seconds; the engine uses a 15 s connect timeout and a small pool.
- **Gemini's free tier may use prompts to improve Google products.** Only text that already passed the PII firewall is sent, but the support questions themselves are still user text. Prefer Groq for user-text agents (orchestrator, reviewer, already the default), or move to a paid Gemini key before real traffic.
- Free quotas are small (Groq about 8k tokens/min on the gpt-oss models). A 413 or 429 falls through to the other provider; if both are exhausted the job retries with backoff.
- Unverified: `alembic upgrade head` on PostgreSQL, `SKIP LOCKED`, the advisory-lock scheduler, the Google Docs / Gmail MCP servers.
