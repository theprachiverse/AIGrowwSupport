# Implementation Status

> **As of:** 2026-12-07 · **Source of truth for:** what is built, what is verified, what is open. Phases follow `implementation.md` §3.

## Summary

**2 of 14 phases are complete** (Phase 0 and Phase 1, each with the caveats below). Two more phases have working prototypes that are **not yet part of the backend**: the retrieval stack (Phase 3) and the review analysis (Phase 6). Phases 2, 4, 5, 7–13 are not started.

Rough progress by phase count: **about 14% complete, about 30% if prototype work is counted**. Phases are not equal in size; the response loop (5), weekly loop (6) and evals (11) are the heaviest.

## Phase table

| Phase | Name | Status | Evidence / what is left |
|---|---|---|---|
| 0 | Bootstrap + inventory | **Done, with 3 caveats** | Layout, FastAPI `/health`, worker, `docker-compose.yml`, `Makefile`, CI file, `settings.py`, empty `sources.yaml`/`policy.yaml`. **Open:** Docker never run (not installed); CI never run on GitHub (no remote); the M1/M2 inventory is mostly "NEEDED" (`inventory.md` §3). |
| 1 | Privacy firewall | **Done** | `backend/app/privacy/` (normalizer, detectors, Verhoeff, `RedactedText`, log scrubber, 422 handler). 137 tests pass + 1 documented expected failure; `ruff` and `mypy` clean. The Hypothesis property test runs with `max_examples=500`, so that exit criterion is met. |
| 2 | Database, job queue, scheduler | Not started | Needs Postgres/pgvector (Docker not available locally). |
| 3 | Corpus and retrieval | **Prototype only** (outside `backend/`) | `scripts/ml/` hybrid retrieval: BM25 + `bge-small-en-v1.5` + RRF + cross-encoder rerank. **Eval (48 questions): strict hit@5 94%, MRR 0.899.** Still to do: port into `app/retrieval`, `sources.yaml` + `is_allowed()`, chunk schema, snapshots. |
| 4 | LLM wrapper | Not started | |
| 5 | Response loop | Not started | Needs `policy.yaml` catalogue and the guards. Design note: "app not working" style questions should get a deterministic reply, not retrieval. |
| 6 | Weekly loop | **Data + model choice only** | 8,828 reviews collected (W37–W48). Embedding comparison done (below). No clustering/pulse code in the backend yet. |
| 7 | Approval gate + MCP executor | Not started | Blocked on the Google Docs/Gmail MCP tool names and schemas. |
| 8–10 | Loop connection, API/auth, frontend | Not started | |
| 11 | Evaluations | Not started | `evals/generators/` skeletons exist. The 48-question set needs relabelling to the route labels in `eval.md` §4; about 200 more questions to be mined from help titles. |
| 12–13 | Deployment, demo, submission | Not started | |

## Data state (local only: `data/corpus`, `data/index`, `data/incoming`, `logs` are git-ignored)

- **Corpus: 91.3 MB** across 17 sources, about 9,500 documents (target 100–150 MB; about 9 MB short of the minimum). About 68 MB is first-party or official; about 23 MB is non-citable blog text.
- **Index: 282 MB**, about 77,000 chunks, `bge-small-en-v1.5` (384-dim). Rebuild: `uv run --python 3.12 python scripts/ml/build_index.py`.
- **Groww help centre: 827 of 956 articles**, all categories indexed. 129 are empty client-rendered shells. The answers on `/help/most-asked` sit behind the disallowed `/v1/api/*`, so they were not fetched; 8 of its 11 questions already have their own article.
- **Empty sources:** Franklin Templeton and ICICI Prudential are JavaScript shells (no static text); HDFC returns 403. Not worked around. The blank files were deleted.
- **Reviews:** `data/incoming/reviews-2026-W37_to_2026-W48.csv`, 8,828 rows after filters (emoji, Hindi, Hinglish removed). PII-redacted before writing.
- **Promoted to tier 2 by exact URL** (`data/promote.json`): the mutual-fund beginner guide and `open-demat-account-on-groww`. Not citable.

## Findings worth keeping

- **Embedding choice for reviews** (2 weeks, 402 clustered reviews; no hand labels, so keyword weak labels were used): `bge-small` NMI 0.31 and seed-stability ARI 0.67; `all-MiniLM-L6-v2` is 2.5× faster but 0.20 NMI and less stable; `bge-base` is 3× slower with no gain; the multilingual model is not better. **Keep `bge-small`.** Silhouette is about 0.05 for every model: short app reviews do not form clean clusters, so the pulse needs keyword/extractive steps next to clustering, not clustering alone.
- **Known retrieval misses** (3 of 48): SEBI SCORES, SEBI scheme categories, stamp duty on purchases. The content exists; long scheme documents outrank it.
- **No Groww-specific FAQ dataset exists** on Hugging Face or Kaggle. Generic or synthetic ones would break the official-sources rule. Use them for question phrasing only.

## Open items (owner input needed)

1. The 5 HDFC scheme URLs and which sources were in Milestone 1 (`inventory.md` §3, questions 1–3).
2. The Google Docs and Gmail MCP servers' tool names and argument schemas (Phase 7).
3. Optionally a pasted answer for "How can I change my SIP date or amount?" (no help article found).
4. Whether to render Franklin and ICICI with a headless browser (not recommended yet; retrieval is already 94%).

## Next steps (in order)

**Next run starts with D1 (question mining) and D3 (corpus PII and dedupe pass), per the owner on 2026-12-07.**

The full queue, with approvals and blockers, is in **`Docs/backlog.md`**. The short version:

1. Mine about 200 real questions from help-article titles, FAQ headings and review themes, and extend the eval set.
2. Corpus pass: dedupe by content hash and run the Phase 1 redactor over the whole corpus.
3. Phase 2 (database), then port retrieval into `backend/app/retrieval` (Phase 3).
4. Weekly-loop prototype on the collected reviews: extractive/keyword steps plus `bge-small` clustering.

## Resuming after a restart

- Nothing is running in the background.
- Python: `uv run --python 3.12 python ...` (bare `python` is a Store stub). `scripts/ml` needs `import winenv` first. Node scripts: `node scripts/collect/<name>.mjs`.
- Checks: `cd backend; uv run pytest; uv run ruff check .; uv run mypy app`.
- Retrieval eval: `uv run --python 3.12 python scripts/ml/eval_retrieval.py -k 5 --show-misses`.
- Re-collect reviews: `cd backend; uv run python -m app.scripts.collect_reviews --weeks 12`.
- Git: local repository only, no remote. `data/corpus`, `data/index`, `data/incoming` and `logs` are **not** in git; copy the project folder to back them up.
