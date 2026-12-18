# Implementation Status

> **As of:** 2026-12-07 · **Source of truth for:** what is built, what is verified, what is open. Phases follow `implementation.md` §3.

## Summary

**Phases 0-9 and 11 are implemented in `backend/` with tests; 10 (frontend), 12 (deployment) and 13 (demo) are not started.** Backend: 399 tests pass (2 documented xfails), `ruff` and `mypy` clean. Evals: 18 checks pass (`Docs/evals.md`).

**What "implemented" means here, honestly:** everything runs end to end against a **scripted fake model** and SQLite. Four things have **never** run: (1) any live Claude call (no API key in this environment); (2) any PostgreSQL path (migration, `SKIP LOCKED`, advisory lock, pgvector SQL): Docker is not installed; (3) a live Google Docs / Gmail MCP call (tool names and arguments in `app/mcp_clients/` are placeholders until the M2 schemas arrive); (4) CI on GitHub (no remote). Treat those as the real remaining risk, not the test count.

## Phase table

| Phase | Name | Status | Evidence / what is left |
|---|---|---|---|
| 0 | Bootstrap + inventory | Done, 3 caveats | Docker never run; CI never run; M1/M2 inventory mostly "NEEDED" (`inventory.md` section 3). |
| 1 | Privacy firewall | Done | 137 privacy tests + 2 strict xfails (documented gaps). **Finding:** the Phase 11 red team found a PAN regrouped in fours leaking; fixed. The redactor is aggressive and built for user input; it must not be run over the public corpus (D3 uses a strict PAN/Aadhaar/UPI audit instead). |
| 2 | Database, job queue, scheduler | Done; **verified on PostgreSQL 16 + pgvector 0.6.2 (2026-12-18)** | 26 tables, migration `0001` (also as `.sql`), atomic claim, backoff, dead status, APScheduler with advisory-lock leadership. |
| 3 | Corpus and retrieval | Done | `app/retrieval/`: BM25 + bge-small + RRF + rerank, one hit per URL, PDF-kind penalty (D4). 48-question eval: 46/48, MRR 0.913 (was 45/48). Allowlist is a **DEV fallback** (tier-1 corpus URLs) until `sources.yaml` gets the M1 list. |
| 4 | LLM wrapper | Done, not run live | `structured()` and `agent_turn()` with strict schemas, refusal / truncation handling, traces, eval recording. |
| 5 | Response loop | Done, not run live | Deterministic guards first (cannot be overridden by the LLM), classifier, agentic RAG with grounding checks and one repair turn, reviewer, templates, human edit/approve/reject. |
| 6 | Weekly loop | Done, not run live | Resumable 10-step runner, <=5 themes, 3 verbatim quotes, 3 actions, <=250 words, explainer <=6 bullets with 2 official sources, independent validator. |
| 7 | Approval gate + MCP executor | Done in **mock mode** | Hash-bound single-action approval, claim + re-hash before any write, unknown outcomes go to `needs_verification` and are never retried. Live path unrun. |
| 8 | Loop connection | Done | Question clusters (topic + scheme, cosine 0.85); 5 or more per ISO week surface in the pulse; published explainers are searched first by the response loop. |
| 9 | API and auth | Done | Google ID-token auth, support / approver roles, every endpoint tested; 409 on stale hash; CORS, request id, 422 never echoes input. |
| 10 | Frontend | Not started | `frontend/` is empty. |
| 11 | Evaluations | Done for the local assembled system | `make eval`; live-model and deployed runs are listed as "not run" in `Docs/evals.md`. |
| 12-13 | Deployment, demo, submission | Not started | |

## Data state (local only: `data/corpus`, `data/index`, `data/incoming`, `logs` are git-ignored)

- **Corpus: about 91 MB** across 17 sources, 9,455 documents after the D3 dedupe (42 duplicates removed; strict PAN/Aadhaar/UPI audit found nothing to scrub) (target 100–150 MB; about 9 MB short of the minimum). About 68 MB is first-party or official; about 23 MB is non-citable blog text.
- **Index: 282 MB**, about 77,000 chunks, `bge-small-en-v1.5` (384-dim). Rebuild: `uv run --python 3.12 python scripts/ml/build_index.py`.
- **Groww help centre: 827 of 956 articles**, all categories indexed. 129 are empty client-rendered shells. The answers on `/help/most-asked` sit behind the disallowed `/v1/api/*`, so they were not fetched; 8 of its 11 questions already have their own article.
- **Empty sources:** Franklin Templeton and ICICI Prudential are JavaScript shells (no static text); HDFC returns 403. Not worked around. The blank files were deleted.
- **Reviews:** `data/incoming/reviews-2026-W37_to_2026-W48.csv`, 8,828 rows after filters (emoji, Hindi, Hinglish removed). PII-redacted before writing.
- **Promoted to tier 2 by exact URL** (`data/promote.json`): the mutual-fund beginner guide and `open-demat-account-on-groww`. Not citable.

## Findings worth keeping

- **Embedding choice for reviews** (2 weeks, 402 clustered reviews; no hand labels, so keyword weak labels were used): `bge-small` NMI 0.31 and seed-stability ARI 0.67; `all-MiniLM-L6-v2` is 2.5× faster but 0.20 NMI and less stable; `bge-base` is 3× slower with no gain; the multilingual model is not better. **Keep `bge-small`.** Silhouette is about 0.05 for every model: short app reviews do not form clean clusters, so the pulse needs keyword/extractive steps next to clustering, not clustering alone.
- **Known retrieval misses** (3 of 48): SEBI SCORES, SEBI scheme categories, stamp duty on purchases. The content exists; long scheme documents outrank it.
- **No Groww-specific FAQ dataset exists** on Hugging Face or Kaggle. Generic or synthetic ones would break the official-sources rule. Use them for question phrasing only.

- **D1/D2:** `data/eval/question_bank.jsonl` (200 questions ranked by review demand), `review_gaps.json` (themes no article answers), and a 292-row labelled eval set (`questions.jsonl`, `routes.jsonl`, `bank_retrieval.jsonl`). The refusal matrix (40 phrasings) and the 12 risky-wording factual controls pass.
- **Open product gap (D5):** a deterministic "app not working / cannot log in" reply is not implemented; those questions currently fall to the corpus search.
- **Unverified by design:** the weekly loop's pulse quality with a real model, the reviewer's behaviour, and clustering on the real 8,828 reviews (silhouette about 0.05, so labels rely on the LLM plus keyword terms).

## Session 2026-12-08: live providers, retrieval, ML, frontend (details: `deploy.md`)

- **Gemini + Groq support** (`app/llm/providers.py`, `routing.py`): per-agent routing with fallback, free-tier rate limiter, cooldowns, response-format degradation, one repair turn for invalid JSON. `python -m app.scripts.llm_check` verifies a key set. **First live run happened**: a factual question went through Groq 20b (route), Gemini 3.5 flash-lite (answer), Groq 120b (review) in 3 calls and about 3.4k tokens; an advice question was refused by the deterministic guard with zero calls.
- **Bugs found only by going live or by measuring** (all fixed, with regression tests): `strict_schema` silently deleted any field named like a JSON-Schema keyword (the explainer's `title`), so every live explainer would have failed; Gemini's 20-digit tool-call ids and its opaque thought signature tripped the PII guard on the second tool turn; about 7% of real questions retrieve an official chunk with a helpline number or 6-digit figure that the PII guard blocks, which crashed the question and killed the job (now withheld from the model, and a PII-carrying answer becomes a flagged "not covered" draft); the answer footer date came from file mtime and would have become the deploy date (index rows now carry `as_of`); a missing database made trace writes hang for minutes.
- **Retrieval**: sparse BM25 (48x faster, identical scores), tuned rerank budget, query caches, 47 MB production bundle, prefetching the best chunks into the first prompt. The documented 46/48 included tier-2 pages; production is 42/48 strict.
- **Weekly clustering**: reviews rated <= 3 stars are clustered into up to 4 themes, praise is one theme, ranking is pain-weighted. On the 12 real weeks the share of low-rated reviews in the top 3 rose from 38% to 88%, and themes became specific (US-stock deposit delays, customer service, charges). Still no hand labels, so this is a proxy, not an accuracy figure.
- **Frontend** (built by another agent) restyled as a "field ledger": warm paper and ink palette, serif display type, numbered nav, printed-offset cards, rubber-stamp firewall badge, day/night modes, self-hosted fonts, route chips removed. Behaviour untouched; lint and build pass. Demo mode still works.
- Tests: 367 pass (was 334), 18 evals pass, ruff and mypy clean.

## Review findings (fixed 2026-12-07, regression tests in `tests/pipelines/test_review_fixes.py`)

- **Worker registered no real handlers** (only `noop`): handlers registered as an import side effect that the worker never triggered, so every `respond`, `weekly_loop` and `execute_action` job would have retried into `dead`. The tests missed it because they called the functions directly. `load_all()` now runs at worker start and on any unknown kind; a test drives the real `worker.drain` for every kind.
- Scheduler enqueued three kinds with no handler (`corpus_refresh`, `expire_actions`, `recover_stale`): added; `corpus_refresh` is an explicit documented no-op.
- Duplicate reviews could crash the weekly run (k-means returning fewer clusters than k breaks `silhouette_score`).
- Stale-action recovery was measured from approval time, so a just-claimed action could be flagged mid-write: new `claimed_at` column (migration 0002).
- A retired explainer could be republished by an old approved action; a question left `processing` by a dead worker was never retried; the pulse header counted only the top 3 themes; allowed-user emails were case-sensitive; an unset `GOOGLE_CLIENT_ID` is now fail-closed.
- Added: per-week advisory lock on PostgreSQL (verified 2026-12-18; it had a leak, fixed), and a test that the migration SQL and the ORM models name the same columns in all 26 tables.

## Open items (owner input needed)

1. The 5 HDFC scheme URLs and which sources were in Milestone 1 (`inventory.md` §3, questions 1–3).
2. ~~Google Docs and Gmail MCP tool names~~ Verified 2026-12-18 against `github.com/theprachiverse/mcp_server` (checkout at `C:/NextLeap/mcp_server`, tools listed over stdio; backend now calls `google_docs_append_text` and `gmail_create_draft`). Still unrun live: the saved Google token is stale, so a live write needs `npm run auth` there first.
2b. ~~An Anthropic API key~~ Groq and Gemini keys are in `.env`; the first live response ran on 2026-12-08. The weekly loop has not yet run live.
2c. A Groww help URL for the account-specific refusal (currently a SEBI complaint page).
3. Optionally a pasted answer for "How can I change my SIP date or amount?" (no help article found).
4. Whether to render Franklin and ICICI with a headless browser (not recommended yet; retrieval is already 94%).

## Next steps (in order)

Full queue with approvals: `Docs/backlog.md`.

1. Phase 10 frontend. (A review pass over Phases 2-9 is done: see "Review findings" below.)
2. When a key exists: run the `live` smoke test, then a live weekly run on `data/incoming/` reviews.
3. Docker itself (`docker compose up`) is still unrun: there is no Docker or WSL on the dev machine. PostgreSQL was verified with an embedded server instead (see the 2026-12-18 session notes).
4. Crawls from the backlog (B1-B4), C1 App Store reviews, D5 deterministic app-trouble reply.

## Resuming after a restart

- Nothing is running in the background.
- Python: `uv run --python 3.12 python ...` (bare `python` is a Store stub). `scripts/ml` needs `import winenv` first. Node scripts: `node scripts/collect/<name>.mjs`.
- Checks: `cd backend; uv run pytest; uv run ruff check .; uv run mypy app`. Evals: `make eval` (writes `Docs/evals.md`). Never run `ruff --fix` from the repo root: it rewrites `scripts/ml`.
- Retrieval eval: `uv run --python 3.12 python scripts/ml/eval_retrieval.py -k 5 --show-misses`.
- Re-collect reviews: `cd backend; uv run python -m app.scripts.collect_reviews --weeks 12`.
- Git: local repository only, no remote. `data/corpus`, `data/index`, `data/incoming` and `logs` are **not** in git; copy the project folder to back them up.

## Session 2026-12-18: PII false positives fixed, live MCP verified

- **Root cause of the "about 7%" guard blocks (measured 22% of real prompts, 43 of 194):** not helpline numbers. The app's own `[chunk_id: source:slug:n:8hex]` markers (hash such as `6e978245`, slug such as `how-to-open-sip-account`) looked like an OTP / account number to the outbound guard, and some corpus titles are raw file names (`factsheetmay2220220531 070541`). Fix: chunk ids are masked (same length) before the three verification scans of our own data (outbound LLM guard, model output, trace JSON columns); never at intake or for human text. Titles are cleaned in `retrieval.search.safe_title`. After the fix 0 of 194 prompts are blocked; chunk bodies with real helplines are still withheld (5 questions). Tests: `tests/privacy/test_chunk_ids.py`.
- "My PAN is [REDACTED_PAN], how do I complete KYC?" no longer refuses as an account question (stating a value is not asking about one); "what is my KYC status" still refuses.
- **Live MCP (theprachiverse/mcp_server):** a doc was created, text appended and a Gmail draft (never sent) made through `app.mcp_clients` in live mode. Tests: 386 pass, 18 evals pass, ruff and mypy clean.

### First live weekly runs (2026-12-18, Groq + Gemini, 4 real weeks of Play Store reviews, SQLite, mock MCP)

- **Bugs found only by running live, all fixed with tests:** (1) the structured-output PII check read `"quote_review_ids":[8229,8339,8526]` as a 12-digit account number: only string values are scanned now (`llm.client._free_text`); (2) internal `src-<hash>` source ids, source-URL file names with long digit runs and our own `[8063]` review-row labels in prompts also tripped the guard (all masked in internal scans only; query strings and user text are never masked); (3) the pulse writer returned theme lines in the wrong order ("Hidden Charges: users praise the app"): `misaligned_theme_lines` (embedding check, retry with feedback).
- **Results:** W48, W40, W44 reach `awaiting_approval` with 4 actions each; W47 stops at `needs_attention` ("explainer failed its checks twice", the designed human path). A run costs about 8-26k input and about 1k output tokens.
- **Open quality issues:** near-duplicate themes (W48 "Brokerage and Fees" / "High Charges & Fees"; W44 "App Performance Issues" / "App performance issues (2)"); explainers can cite mutual-fund scheme documents (SBI KIM) for complaints about the broker's own stock-trading charges, which the corpus does not cover; 67% of reviews are under 4 words and excluded from theming.


## Session 2026-12-18 (later): quality fixes, full end-to-end run, PostgreSQL verified

**Quality fixes (each with tests)**
- Near-duplicate themes are merged by category (`merge_same_category`, praise and `other` never merged). Pulse theme lines that sit closer to another theme are caught by `misaligned_theme_lines` and retried with feedback.
- An LLM relevance judge (`explainer_relevance_system.md`) rejects an explainer whose official sources do not answer the confusion: the run stops at `needs_attention` instead of offering an irrelevant explainer.
- The pulse header counts reviews too short to theme and how many of them were rated 1-3 stars.
- The outbound PII guard now scans decoded text, not JSON escapes: an en dash serialised as `–` glued "2013" to "30 percent" and read as an OTP (found live in the E2E run).
- Classifier and reviewer prompts: how-to and definition questions stay factual even with a PAN or Hinglish in them (was refused as account-specific or suitability).
- `GET /weekly-runs/{id}` now returns `repeated_questions`, which the Pulse page already read.

**Bugs found by running the whole system, fixed**
- The worker process died on one transient DB error (`database is locked`) and nothing was drafted afterwards. The loop now logs, backs off 5 s and continues. SQLite file databases get a 30 s timeout and WAL.
- PostgreSQL only: the per-week advisory lock was never released (`Connection.close()` returns the connection to the pool), so every later run of that week returned -1 "already running". Now released explicitly. SQLite could not show this.
- Frontend: a signed-out user saw mock data with only a small "demo data" tag; there is now a visible banner. In production the NextAuth secret no longer falls back to a built-in string (the build still works without one).

**What ran, and the results**
- Full system E2E (HTTP API with a fake-token verifier, worker, live Groq and Gemini, live Google Docs and Gmail through the MCP server, 18 questions, three weekly runs, approvals, edits, canonical reuse, 56 checks): **55/56 on SQLite and 55/56 on PostgreSQL**. The one miss is the same both times: W40 stopped at `needs_attention` ("explainer failed its checks twice"), the designed human path. Earlier runs of the same week reached `awaiting_approval`, so explainer success is **not stable run to run**.
- PostgreSQL 16.2 with pgvector 0.6.2 (embedded server from the `pgserver` package, not Docker): migrations 0001-0002 apply (28 tables); the 69 pipeline tests pass against it (`TEST_DATABASE_URL=postgresql+psycopg://...`, database prepared with `alembic upgrade head`); the API plus worker E2E passes; `hybrid_search_pg` (vector + full-text, RRF) returns ranked hits. Only 10 chunks were in the table, so this proves the SQL and types, not retrieval quality at scale. The production index is still the local one.
- Tests: 399 pass (2 documented xfails), 18 evals pass, ruff check and mypy clean. `ruff format --check` would reformat 30 files (style drift, not enforced).
- Frontend: `next build`, `tsc` and ESLint clean; all routes serve. No frontend tests exist. Real Google sign-in was not exercised: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` and `NEXTAUTH_SECRET` are empty.

**Still open**
- Docker and the compose file have never run; CI has never run.
- With no API key set, startup fails late with a raw Anthropic `TypeError` instead of a clear message. A database that is down stalls about 30 s per LLM call (trace writes).
- Explainer quality is unstable (above). Theme quality depends on the model; spot checks looked good but there is no automatic grader.
- Keys: Groq and Gemini are set; `ANTHROPIC_API_KEY` is empty (optional, never an automatic fallback); `GDOC_PULSE_DOC_ID` is empty; `GMAIL_PULSE_TO` needs the real recipient. Two "GrowwAI MCP smoke test" Google docs and one Gmail draft from testing still exist in the connected account and can be deleted.

## Session 2026-12-18 (review fixes: frontend auth, demo layer, backend config errors)

- **Frontend:** the fake backend moved out of `lib/api.ts` into `lib/demoBackend.ts` and is **opt-in** (`NEXT_PUBLIC_DEMO_MODE=true`). A signed-out visitor now gets a sign-in screen, never mock data. Google ID tokens are refreshed (`access_type=offline`, refresh in the NextAuth `jwt` callback, `RefreshTokenError` shows a re-sign-in screen); `getSession()` is cached for 30 s and a 401 retries once with a fresh token instead of looping through `signIn()`.
- Roles come from the API (`GET /me`, the allow-list is the authority); the Approvals and Explainers pages hide approver-only buttons from `support` users. Nav badges no longer show invented numbers before the first load.
- Pulse page: repeated-question prose parsing removed (the API sends them structured); "View review" now opens the theme that contains the review; status badge and week helpers extracted (`lib/pulse.ts`, `RunStatusBadge`).
- Frontend tests added (vitest, `npm test`): PII hints, auth refresh, API errors, pulse helpers, demo backend.
- **Backend:** no LLM key now raises `LLMNotConfigured` with a clear message (and the worker logs it at start) instead of a bare Anthropic `TypeError`; trace writes pause for 60 s after a database connection failure instead of stalling every LLM call; `ruff format` applied to `backend/`.
- Not changed: explainer stability (some runs still stop at `needs_attention`), the large `weekly_loop.py` / `providers.py` files, Docker/CI (never run; not needed for Railway/Vercel, which build in their own cloud).

## Session 2026-12-18 (evening): problem-statement audit, docs and email, chunker

- **Audit against the problem statement:** `Docs/requirements_coverage.md` maps every requirement to a test or states that it is open. New suite `evals/test_problem_statement.py` (23 checks); all **41 evals pass**. Found and fixed: Sources panel never had a last-checked date (and the UI invented one); two paraphrases of return maths and return comparisons got past the code-level guards.
- **Still not done:** deployment; the five HDFC URLs corpus; browser end-to-end tests; a live demonstration of the loop connection.
- **Google Doc and Gmail:** with no `GDOC_PULSE_DOC_ID` the first approved doc action creates a Google Doc (`GDOC_PULSE_TITLE`) and later ones append to it; the approval cards link to the document and the Gmail draft. An approver can **send** a reviewed draft (`POST /actions/{id}/send`, action type `GMAIL_SEND_PULSE`): off unless `GMAIL_SEND_ENABLED=true`, a separate click with a confirmation, bound to the draft hash, one send per pulse. Migration `0003` (`external_url`, new action type). The app still never sends on its own.
- **Chunker:** a heading is never left at the end of a chunk (it moves to the start of the next), in `scripts/ml/build_index.py` and `backend/app/retrieval/chunk.py`. Before: 21% of chunk boundaries ended on a heading, and 1,925 of them were followed by a rate or figure line (e.g. the pricing page's "0.10% with min ₹100" lost its "NRI brokerage charges" label). After: 3.3% and 3. At most 2 short heading lines travel, and no chunk exceeds 1,400 characters (a first version had no such cap and produced chunks of up to 10,771 characters; a regression test now pins the bound). The backend chunker and `scripts/ml/build_index.py` produce identical chunks on all 9,671 corpus documents. Tier-1 and curated indexes are rebuilt from this version.
- Backend tests: 430 pass (2 documented xfails); the approvals and API suites also pass on the embedded PostgreSQL (52); evals 41; frontend 25 (tsc and ESLint clean). Not run: `next build` (a dev server was using `.next`).
- **Index rebuilt and production bundle rebuilt (2026-12-18, night).** Tier-1 sources and the curated Groww pricing source were re-indexed with the fixed chunker. Retrieval eval (tier 1, 48 questions): **43/48 strict (unchanged, same 5 misses), MRR 0.799 (was 0.827), 48/48 lenient**. Four questions changed rank: one 5 to 3, three 1 to 2 (the SBI scheme PDF now outranks the expense-ratio explainer for "maximum total expense ratio"). Accepted: no answer was lost, and the agent reads several chunks per question. Bundle: 48,266 chunks, all tier 1, none over 1,400 characters, 3.2% of chunks end on a heading (was 15.0%). Freshness dates were kept at the real fetch dates (6 and 18 Dec), not the rebuild date. The old index and bundle are in `growwai-local/index_backup` (outside the repo).
- Rebuilding is slow on a 4-core laptop (about 5 to 8 chunks per second, about 1.5 hours for tier 1). The old tier 2 and 3 index files were not rebuilt.
