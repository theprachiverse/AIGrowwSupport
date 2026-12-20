# Implementation Status

> **As of:** 2026-12-19 · **Source of truth for:** what is built, what is verified, what is open. Phases follow `implementation.md` §3. The sections below the summary are dated session notes; where an older note disagrees with the summary, the summary wins.

## Summary (2026-12-19)

**Everything in the problem statement is built and checked locally; the only thing not done is the act of deploying** (it needs your Railway, Vercel and Google accounts: steps in `Docs/deploy.md`). Backend: 469 tests (2 documented xfails; 3 live-model tests are deselected by default), `ruff` and `mypy` clean. Evals: 41 pass. Frontend: 29 tests, `tsc`, ESLint and `next build` clean. **Browser end-to-end** (`node e2e/run.mjs`: real API + worker + Next.js + Chrome, live Groq/Gemini, MCP mocked): see "Session 2026-12-19" below for the last result.

**What has still never run:** the Docker image build and `docker compose` (no Docker on this machine; Railway builds the image in its cloud); CI on GitHub; Google sign-in from a deployed Vercel domain (the client id and secret are not set); the Railway pgvector template. Live Docs/Gmail writes were verified on 2026-12-18 over stdio; the new HTTP transport to the MCP server is tested against a real Streamable-HTTP server, not against the deployed one.

## Deployed state (2026-12-20)

Live on Streamlit Community Cloud (`https://aigrowwsupport-fxhr5d9d5han8fjtykynyq.streamlit.app/`), checked end to end by a headless browser after the last reboot: all five pages load, the "Weeks at a glance" chart, Week-over-Week comparison, Trace dialog, pulse (themes, three verbatim quotes, three actions, 235/250 words) and Approvals (22 awaiting) work, and the dark theme applies. Tests: backend 508 passed (2 documented xfails), Streamlit 61 passed, browser UI suite 36/36, evals 41 passed. Added since 2026-12-19: Week-over-Week, weeks chart, New revision, send confirmation with editable recipients (migration 0004), rate-limit handling (`needs_attention`), top navigation. Submission documents: `Docs/evals-report.md`, `Docs/source-manifest.md`, `Docs/demo-5min.md`. Not verified live: sending an email (off by default; needs `GMAIL_SEND_ENABLED` and live MCP secrets set by the owner), and any live-model answer quality (free quotas exhausted).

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
| 10 | Frontend | Done | Five views, light/dark, 29 unit tests, production build, driven by a real browser in `e2e/run.mjs`. |
| 11 | Evaluations | Done for the local assembled system | `make eval`; live-model and deployed runs are listed as "not run" in `Docs/evals.md`. |
| 12 | Deployment | Kit done for Railway + Vercel, **not deployed** | `railway.json`, `deploy/railway/`, `frontend/vercel.json`, `Docs/deploy.md`. Needs your accounts. |
| 13 | Demo, submission | `README.md` and `Docs/demo.md` written | The demo itself is for you to run. |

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
- Git: remote `github.com/theprachiverse/AIGrowwSupport` (public), `main`. `data/corpus`, `data/index`, `data/incoming` and `logs` are **not** in git; copy the project folder to back them up.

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

## Session 2026-12-19: Railway + Vercel kit, browser end-to-end, robustness fixes

**Deployment (not deployed, kit ready):** see `Docs/deploy.md`. Backend on Railway (one container for API + worker, Postgres with pgvector, the Google MCP service as its own service reached over Streamable HTTP with a bearer token); frontend on Vercel. `data/prod_index/` is committed so Railway can build from git. Tested: the HTTP MCP transport against a stand-in server and against the real Node `mcp_server` (valid token reaches the tool and a tool error maps cleanly; wrong or no token is reported as an unknown outcome, never retried); migrations 0001-0003 on PostgreSQL 16 + pgvector and 162 pipeline/API/job/db tests on it. Not tested: the Docker build itself, Railway's pgvector template, Google sign-in on a Vercel domain.

**Bugs found by testing and fixed (all with tests):**
- MCP: the SDK result field is `structured_content` (the old name silently returned no data; the live Docs/Gmail flow only worked through the text-parsing fallback), and a definite tool failure was reported as an unknown outcome because it was raised inside the SDK's task group.
- **Groq fallback never worked for the answer agent**: gpt-oss returns its finished JSON answer as a failed tool call (`tool_use_failed`, sometimes wrapped as `{"name":"json","arguments":...}`), so every question died whenever Gemini was unavailable. The answer is now recovered when it carries every required field; it still goes through the PII scan and the grounding checks.
- **Explainer instability (the open issue from 2026-12-18):** the official corpus mostly holds fund documents, so a complaint about the broker's own charges has no answer in it and the run stopped at `needs_attention`. The explainer step now tries up to 3 different confusions before stopping, and runs before the pulse so the pulse describes the confusion that was answered.
- Frontend: `/pulse` redirected to a hard-coded week (2026-W49); it now opens the newest run, else last week.
- Sources page: seeded sources had no last-checked date; they now get the index's real fetch date.
- Your `.env` had a stray line splitting `GEMINI_MODEL=gemini-3.5-flash` / `-lite`, which selected the stalling model (every answer waited out four Gemini timeouts). Fixed; backup in `logs/env.backup.before-fix`.

**Product:** D5 done: `APP_TROUBLE` route (login / crash / app not opening) gives fixed troubleshooting steps with no LLM call, is checked after the advice/comparison/returns guards and before the account guard, and repeats cluster into the weekly pulse. Its link is the SEBI complaint page until you approve a Groww help article ("I am unable to login to Groww") as a tier-1 link (`data/promote.json`, then rebuild the index).

**Data (checked again):** corpus about 145 MB, 11,419 documents, 24 sources, after adding Motilal Oswal, Axis and Mirae (robots.txt read first; LIC and Canara block AI crawlers, HDFC and Nippon refuse access: skipped; Mirae stopped itself after repeated blocks, not evaded). D3 dedupe removed 74 duplicate documents; the strict PAN/Aadhaar/phone/email scan over the shipped index (48,266 chunks), the corpus and the 8,828 reviews found nothing. Retrieval eval on the full local index: 45/48 strict (94%), 47/48 lenient, MRR 0.889. **The three new AMCs are in `data/corpus/` but not in the retrieval index** (about 2 hours of embedding, and the bundle would pass 90 MB: use Git LFS or a release asset first).

**Browser end-to-end (`node e2e/run.mjs`):** real API + worker + Next.js build + Chrome, live Groq/Gemini, MCP mocked. Result of the best full pass (run 3): response loop 10/10 questions with the right route, one citation, at most 3 sentences, PAN redacted and absent from every log; queue renders and an approval click is recorded; weekly run reaches `awaiting_approval` (3 themes, 3 verbatim quotes, pulse 248 words, 4 actions); all 4 actions approved by clicking in the UI and executed by the worker (calls recorded in mock mode: Docs create, 2 appends, Gmail draft); an explainer is published; Sources lists 22 sources with dates. See the final-run note below for the last result.

**Final browser end-to-end (2026-12-19 13:32 IST, on PostgreSQL 16 + pgvector, live Gemini + Groq, MCP mocked): 58 passed, 0 failed, 0 warnings.** All 10 live questions drafted with the right routes; the weekly run reached `awaiting_approval` (3 themes, 207-word pulse, 3 verbatim quotes, 4 actions); 4 actions approved by clicking and executed by the worker; the explainer was published and a following question was answered by `CANONICAL_REUSE`; the five repeated exit-load questions surfaced in the pulse; no dead jobs, no PAN in any log, no browser console errors. Reproduce: `E2E_DATABASE_URL=postgresql+psycopg://... node e2e/run.mjs` (or without it for SQLite).

**Still open:** deploy (your accounts), the five HDFC URLs, tier-1 approval for the Groww login help link, indexing Motilal/Axis/Mirae (needs Git LFS or a release asset first), and the free-tier LLM quotas, which will not carry real traffic.

## Hosting research and small-host validation (2026-12-19, later)

- Render needs a card (owner confirmed) and has 512 MB; Hugging Face free Docker Spaces are closed to new accounts; Railway is paid. See "Free hosting" in `Docs/deploy.md` for the sourced table.
- Added opt-in switches `RERANK=off`, `RUN_WORKER_IN_API=true` and a float16 in-memory index; defaults unchanged. `E2E_LITE=1 node e2e/run.mjs` runs the whole browser suite in that configuration: 58 passed, 0 failed, 1 warning (the explainer-reuse question was answered `FALLBACK_NOT_COVERED` in that run; it passed in the full configuration, so it is LLM-wording-dependent), peak process memory 863 MB.
- Not done: a free hosted backend for the Next.js frontend. (MCP: see the Vercel entry below.)

## Streamlit version (2026-12-19, later)

`streamlit_app/` runs the whole system in one Streamlit process: the FastAPI app is called in-process (same privacy firewall, same approval hashes, same roles), the worker is a thread, and the five screens mirror the Next.js UI (same labels, palette, grouped sidebar, KPI tiles, cards, routing trace, payload preview). Sign-in is fail-closed (Google `st.login` with an allow-list and/or access codes with a process-wide lock-out after 8 wrong codes; the dev identity works only when `APP_ENV=dev`).

- **Browser end-to-end** (`node e2e/streamlit.mjs`: Chrome drives the Streamlit app, live Groq/Gemini, MCP mocked, SQLite): **25 passed, 0 failed, 1 warning**, with the reranker on and again with `RERANK=false` (the warning is the same soft one as before: the explainer-reuse question was answered by normal retrieval). It covers 10 questions through the form (including a PAN, advice, account and out-of-domain), CSV upload, a weekly run reaching `awaiting_approval`, 4 approvals executed by the worker thread, MCP calls recorded in mock mode, a published explainer, and no PAN anywhere in the page or log.
- **Headless tests** (`uv run pytest ../streamlit_app/tests` from `backend/`, 6 passed): nothing shown with no sign-in configured, dev identity ignored outside dev, access-code login with the support role, lock-out after repeated wrong codes, every page renders.
- **Peak process memory over the whole run:** 1369 MB with the reranker, 919 MB with `RERANK=false`. Streamlit Community Cloud's limit is reported (third-party sources, not confirmed on its own pages) as about 2.7 GB with throttling from about 690 MB, so **whether it fits has not been verified on the real host.**
- Not run on the real host: Streamlit Community Cloud itself (needs your GitHub-linked account and a public repo).
- **Plan of record:** deploy the Next.js frontend on Vercel first (no code change; only `NEXT_PUBLIC_API_URL` and the auth variables), then decide the backend host. Steps: `Docs/deploy.md`, "Plan of record".

## Full re-verification (2026-12-19, end of day)

Run on a clean working tree at commit `5a23d37`, nothing deployed anywhere:

| Check | Result |
|---|---|
| `ruff check`, `mypy app` | clean (86 source files) |
| Backend tests | 469 passed, 2 documented xfails, 3 live-model tests deselected |
| Assembled-system evals (`evals/`) | 41 passed |
| Streamlit headless tests | 6 passed |
| Frontend: ESLint, `tsc`, vitest, `next build` | clean, 29 tests passed, 9 routes build |
| Browser e2e, Next.js (`node e2e/run.mjs`, live Groq/Gemini, MCP mocked, SQLite) | **59 passed, 0 failed, 0 warnings**: 10 questions routed and cited, weekly run to `awaiting_approval` (3 themes, 209-word pulse), five repeated questions surfaced, 4 approvals executed, **canonical reuse answered a question from the published explainer**, no dead jobs, no console errors, no PAN in any log |
| Browser e2e, Streamlit (`node e2e/streamlit.mjs`) | **25 passed, 0 failed, 1 warning**: the explainer-reuse question was answered by normal retrieval (soft, wording-dependent check); peak memory 1362 MB with the reranker |

Decision (owner): **Anthropic is not used.** The `ANTHROPIC_API_KEY` was removed from the local `.env`; the code still supports Claude (`LLM_PROVIDER=anthropic` or `LLM_ROUTES`), but the API has no free tier, so the deployment runs on the free Groq and Gemini keys only. The key was never committed.

## MCP server on Vercel (2026-12-19, evening)

The Google Docs/Gmail MCP server (`theprachiverse/mcp_server`, commit `677c115`) now has a Vercel entry (`app.js`, `src/vercel.ts`, `docs/vercel.md`; 282 unit tests) and is **deployed at https://mcp-server-roan-theta.vercel.app** on the free Hobby plan. Checked: `/healthz` 200, `/mcp` 401 without the bearer token, 405 on GET. **Live write verified through the app's own MCP client** (`app.mcp_clients` with `MCP_MODE=live`, `MCP_URL`, `MCP_AUTH_TOKEN` in the local `.env`): a Google Doc was created, text appended with a heading, and a Gmail draft created to the owner's own address (never sent). This replaces the earlier statements that MCP has no free host and can only run in mock mode. Still open: the hosted app (Streamlit Community Cloud) that will call it; a Google consent screen in Testing mode expires the login every 7 days.

## Streamlit UI redesign (2026-12-19, night)

Full write-up: `Docs/ui-redesign.md` (audit of old vs current, architecture decision, design system, limits).

- The reference UI is Next.js 14 + Tailwind (not Vite); no commit ever had a navy/cyan palette. The brief's navy + cyan was built as new tokens; the Stitch dark mode is the nearest ancestor.
- Streamlit app rebuilt as an owned design system: custom sidebar with count badges, firewall status and a Light/Dark switch (instant, remembered), stat strips, ranked theme bars with trace dialog, repeated questions, formatted pulse document, HTML tables, restyled queue/approvals/explainers/sources, sign-in card, mobile layout. Backend untouched; CSV upload restored as an optional popover.
- Found by the new tests and fixed: `st.html("")` crashed the app when no badge was due (fresh install); the sign-in form sat outside its card; one angle bracket in a CSS comment dropped the whole stylesheet; the toolbar hid the mobile sidebar button.
- Verified 2026-12-19: `pytest ../streamlit_app/tests` 14 passed; `node e2e/streamlit-ui.mjs` 25 passed on an empty database and 26 on a real week (both themes on all five pages, WCAG AA text contrast, persistence, mobile); `node e2e/streamlit.mjs` (live LLM, mock MCP) 25 passed, 0 failed, peak memory 914 MB with `RERANK=false`.
- Not verified: the redesign on Community Cloud (static font path, first deploy). Nothing is committed or pushed yet.

## Streamlit UI, second pass (2026-12-19, late)

Details: `Docs/ui-redesign.md` section 5b. De-boxed layout (open sections, hairline rows, only inputs/alerts/sign-in/report framed); central display names in `streamlit_app/labels.py` (routes, statuses, actions, reviewer flags, approval checks, the routing trace, privacy placeholders), backend identifiers untouched; real tab styling (Streamlit 1.68 tabs are react-aria elements, the old rules never applied); derived "Completed" label for a run whose actions are all settled (the backend leaves it at `awaiting_approval`); mobile and light-mode fixes.
- Verified: `pytest ../streamlit_app/tests` 52 passed; `node e2e/streamlit-ui.mjs` 31 passed (real data) / 30 (empty database), includes a scan of every page, tab, expander and dialog for raw identifiers; `node e2e/streamlit.mjs` (live LLM, mock MCP) 30 passed, 0 failed, 914 MB peak with `RERANK=false`.
- Not committed or pushed at the time of writing. Support Queue is empty on a fresh database by design; persistence needs `DATABASE_URL` (Neon) in the app secrets.
