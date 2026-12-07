# Implementation Status

> **As of:** 2026-12-07 · **Source of truth for:** what is built, what is verified, what is open. Phases follow `implementation.md` §3.

## Summary

**Phases 0-9 and 11 are implemented in `backend/` with tests; 10 (frontend), 12 (deployment) and 13 (demo) are not started.** Backend: 334 tests pass (2 documented xfails), `ruff` and `mypy` clean. Evals: 18 checks pass (`Docs/evals.md`).

**What "implemented" means here, honestly:** everything runs end to end against a **scripted fake model** and SQLite. Four things have **never** run: (1) any live Claude call (no API key in this environment); (2) any PostgreSQL path (migration, `SKIP LOCKED`, advisory lock, pgvector SQL): Docker is not installed; (3) a live Google Docs / Gmail MCP call (tool names and arguments in `app/mcp_clients/` are placeholders until the M2 schemas arrive); (4) CI on GitHub (no remote). Treat those as the real remaining risk, not the test count.

## Phase table

| Phase | Name | Status | Evidence / what is left |
|---|---|---|---|
| 0 | Bootstrap + inventory | Done, 3 caveats | Docker never run; CI never run; M1/M2 inventory mostly "NEEDED" (`inventory.md` section 3). |
| 1 | Privacy firewall | Done | 137 privacy tests + 2 strict xfails (documented gaps). **Finding:** the Phase 11 red team found a PAN regrouped in fours leaking; fixed. The redactor is aggressive and built for user input; it must not be run over the public corpus (D3 uses a strict PAN/Aadhaar/UPI audit instead). |
| 2 | Database, job queue, scheduler | Done on SQLite; **PostgreSQL unverified** | 26 tables, migration `0001` (also as `.sql`), atomic claim, backoff, dead status, APScheduler with advisory-lock leadership. |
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

## Review findings (fixed 2026-12-07, regression tests in `tests/pipelines/test_review_fixes.py`)

- **Worker registered no real handlers** (only `noop`): handlers registered as an import side effect that the worker never triggered, so every `respond`, `weekly_loop` and `execute_action` job would have retried into `dead`. The tests missed it because they called the functions directly. `load_all()` now runs at worker start and on any unknown kind; a test drives the real `worker.drain` for every kind.
- Scheduler enqueued three kinds with no handler (`corpus_refresh`, `expire_actions`, `recover_stale`): added; `corpus_refresh` is an explicit documented no-op.
- Duplicate reviews could crash the weekly run (k-means returning fewer clusters than k breaks `silhouette_score`).
- Stale-action recovery was measured from approval time, so a just-claimed action could be flagged mid-write: new `claimed_at` column (migration 0002).
- A retired explainer could be republished by an old approved action; a question left `processing` by a dead worker was never retried; the pulse header counted only the top 3 themes; allowed-user emails were case-sensitive; an unset `GOOGLE_CLIENT_ID` is now fail-closed.
- Added: per-week advisory lock on PostgreSQL (unverified there), and a test that the migration SQL and the ORM models name the same columns in all 26 tables.

## Open items (owner input needed)

1. The 5 HDFC scheme URLs and which sources were in Milestone 1 (`inventory.md` §3, questions 1–3).
2. The Google Docs and Gmail MCP servers' tool names and argument schemas (`app/mcp_clients/`; the Gmail tool must create a draft, never send).
2b. An Anthropic API key, to run the `live` test and the first real response and weekly loops.
2c. A Groww help URL for the account-specific refusal (currently a SEBI complaint page).
3. Optionally a pasted answer for "How can I change my SIP date or amount?" (no help article found).
4. Whether to render Franklin and ICICI with a headless browser (not recommended yet; retrieval is already 94%).

## Next steps (in order)

Full queue with approvals: `Docs/backlog.md`.

1. Phase 10 frontend. (A review pass over Phases 2-9 is done: see "Review findings" below.)
2. When a key exists: run the `live` smoke test, then a live weekly run on `data/incoming/` reviews.
3. When Docker exists: `docker compose up`, apply migration `0001`, run the worker against PostgreSQL.
4. Crawls from the backlog (B1-B4), C1 App Store reviews, D5 deterministic app-trouble reply.

## Resuming after a restart

- Nothing is running in the background.
- Python: `uv run --python 3.12 python ...` (bare `python` is a Store stub). `scripts/ml` needs `import winenv` first. Node scripts: `node scripts/collect/<name>.mjs`.
- Checks: `cd backend; uv run pytest; uv run ruff check .; uv run mypy app`. Evals: `make eval` (writes `Docs/evals.md`). Never run `ruff --fix` from the repo root: it rewrites `scripts/ml`.
- Retrieval eval: `uv run --python 3.12 python scripts/ml/eval_retrieval.py -k 5 --show-misses`.
- Re-collect reviews: `cd backend; uv run python -m app.scripts.collect_reviews --weeks 12`.
- Git: local repository only, no remote. `data/corpus`, `data/index`, `data/incoming` and `logs` are **not** in git; copy the project folder to back them up.
