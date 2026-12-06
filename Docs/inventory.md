# Milestone 1 / 2 Inventory

> **Status:** Draft v1 · **Date:** 2026-12-06 · **Phase:** 0 (impl §4, task 6)
> **Decides:** what gets ported into this repo and what gets rewritten. Fill it in **before Phase 3**.
> **Why some cells are open:** the Milestone 1 and 2 code is not in this repository (arch §22.1). Only a person who has it can supply the **Location** column. Nothing below is guessed; open cells say what is needed.

---

## 1. Inventory

| Asset | Milestone | Location | Port as | Notes |
|---|---|---|---|---|
| 5 HDFC scheme URLs + AMFI/SEBI/Groww URLs | M1 | **NEEDED**: the 5 URLs and every other M1 URL | `backend/config/sources.yaml` | Mark each `kind: corpus` or `kind: educational` and each `m1_status`. The 5th scheme is unconfirmed (research §2.1: likely HDFC Large & Mid Cap Fund, code 130498). |
| Page/PDF extractor | M1 | **NEEDED** | `app/retrieval/extract.py` | `hdfcfund.com` returned 403 to automated clients on 2026-12-06 (research §2.1), so the extractor must read **browser snapshots** from `data/snapshots/`. |
| Corpus scope | M1 | **NEEDED**: confirm which non-scheme sources were in M1 | `m1_status` per source | Decides whether KIM/SID, AMFI, SEBI and Groww help sources are confirmed or documented extensions (research §1.1). |
| FAQ corpus (cited Q&A) | M1 | **NEEDED** | Extra chunks with `section="FAQ"` | Must keep source URLs. |
| Refusal rules / prompts | M1 | **NEEDED** | `backend/config/policy.yaml` patterns | Becomes deterministic guards (Phase 5). |
| Review clustering | M2 | **NEEDED** | `app/pipelines/weekly/cluster.py` | Wrap to accept embeddings and return labels. |
| Pulse prompt | M2 | **NEEDED** | `app/agents/weekly/pulse_writer.py` | Convert to structured output. |
| Google Docs MCP server | M2 | **NEEDED** | Run as a subprocess | **Record exact tool names and argument schemas** (see §3). |
| Gmail MCP server | M2 | **NEEDED** | Run as a subprocess | Must support **draft creation** (never send). Record tool names and schemas (see §3). |
| Reviews CSV | M2 | **Collected fresh 2026-12-06** (no M2 CSV existed): `data/incoming/reviews-2026-W37_to_2026-W48.csv`, 8,828 rows, 12 ISO weeks (602–830 per week), plus `.meta.json`. Gitignored. | `data/seed/reviews.csv` | Made by `backend/app/scripts/collect_reviews.py` (`google-play-scraper` 1.2.7, offline). Reviewer name/avatar/replies dropped, text passed through the Phase 1 `redact()`, original IST dates kept. **Filters (user decision):** reviews containing Devanagari (Hindi), Hinglish (marker-word heuristic) or any emoji are dropped (1,917 emoji, 107 Hindi, 232 Hinglish), which biases the data slightly toward plain-text reviews. **Still to do:** copy one chosen week to `data/seed/` as the redacted seed. |

---

## 2. What this repository already has

These came from earlier corpus-collection work (the support-bot corpus), not from Milestone 1 or 2. They may help later phases, but nothing here is treated as an M1 or M2 deliverable until you say so.

| Existing item | What it is | Possible use |
|---|---|---|
| `scripts/collect/*.mjs` (Node) | Polite, robots-aware collectors for Groww, AMFI and SEBI pages | Reference for Phase 3 fetching rules. Respects the robots restrictions noted in the project memory (Groww help-article bodies are disallowed; `hdfcfund.com` is manual only). |
| `scripts/collect/groww_basics.mjs` and `data/corpus/groww-basics.jsonl` | Crawl of the Groww `/p/stock-market-basics` and `/p/investment-basics` hubs and their linked `/p/` articles (53 docs, ~518 KB, indexed as 658 chunks). Added 2026-12-06. | Context only. Tier 2, **not citable** and not in `sources.yaml` (research §1.2). The blog FAQ page `groww.in/blog/faqs-about-investing-in-stocks-on-groww-answered` was already in `groww-blog` (tier 3, also not citable). Its linked articles went to `groww-faq.jsonl` (2 new docs, tier 3, 12 chunks). `groww-pages.jsonl` (32 docs, ~195 KB, 255 chunks) holds `groww.in/p`, `/trust-and-safety`, `/help/most-asked/mostaskedfaq` and the fund-category `/p/` articles they link to (tier 2, non-citable). |
| `scripts/ml/*.py` | Embedding and index builder using `fastembed` (`BAAI/bge-small-en-v1.5`, 384-dim), plus retrieval benchmarks | Matches the embedding choice in arch §4 and `chunks.embedding vector(384)`. |
| `data/corpus/*.jsonl`, `data/index/*` | **91.3 MB** of text (17 sources, about 9,500 documents) and 282 MB of embeddings (`bge-small-en-v1.5`, about 77,000 chunks), tier-tagged (1 official, 2 first-party, 3 third-party). Target was 100–150 MB. | **Not citable as-is.** Only tier-1 official documents on the allowlist may be cited (PS §6). Git-ignored, so it is **local only** and must be backed up by copying the folder. Rebuild the index with `scripts/ml/build_index.py`. |
| `groww-curated.jsonl` + `data/promote.json` | Two Groww blog guides promoted to tier 2 **by exact URL**, on the owner's approval: `mutual-funds-things-you-should-know-as-a-beginner` and `open-demat-account-on-groww` | Fills concept and "how do I open an account" gaps. Still **not citable** unless added to M1 and `sources.yaml`. |
| `groww-help.jsonl` | 827 Groww help-center articles, found through the public `support-sitemap.xml` (never `/v1/api/*`); all categories indexed. 129 articles are empty client-rendered shells and are missing. | Real customer-question phrasing; tier 2, not citable. |
| `scripts/ml/*.py`, `data/eval/questions.jsonl` | Hybrid retrieval (BM25 + bge-small, RRF, cross-encoder rerank). **Eval on 48 questions: strict hit@5 94% (45/48), MRR 0.899** | Prototype for Phase 3; not yet ported into `backend/app/retrieval`. |
| `data/eval/questions.jsonl` | Question set from the earlier work | Candidate input for `data/seed/questions.jsonl`; needs relabelling to the route labels in `eval.md` §4. |

**Windows note for Phase 3.** On this machine `onnxruntime` does not load without the `msvc-runtime` package and an `os.add_dll_directory` call made *before* importing `fastembed` (`scripts/ml/winenv.py`). The backend declares `fastembed` but not `msvc-runtime`, so local embedding on Windows will need the same workaround. Linux containers and CI are not affected.

---

## 3. Open questions for the project owner

1. **Where is the Milestone 1 corpus?** The 5 HDFC scheme URLs, and any other URLs it cites.
2. **Which scheme is the 5th?** Research lists HDFC Large & Mid Cap Fund (130498) as the likely one; alternatives are HDFC ELSS Tax Saver (119060) and Balanced Advantage (118968).
3. **Which non-scheme sources were in M1?** KIM/SID/factsheet PDFs, AMFI pages, SEBI pages, Groww help articles. Anything else is a documented extension.
4. **Where are the Milestone 2 pieces?** Clustering code, pulse prompt, and the Google Docs and Gmail MCP servers.
5. **MCP tool names and schemas.** For each server, the tool used to append to a Google Doc and to create a Gmail draft, with its argument schema. The Phase 7 executor is written against these.
6. **Reviews CSV.** The M2 export, or confirmation that a fresh export for one target ISO week is needed (research §4).

---

## 4. Phase 0 exit criteria (impl §4)

| Criterion | Status |
|---|---|
| `docker compose up` starts `db`, `api` (200 on `/health`) and `worker` (logs "worker started") | **Not run:** Docker is not installed on this machine. The same commands were run directly and pass (API `/health` → 200, worker logs `worker started`). `docker-compose.yml` and the `Dockerfile` still need a first real run. |
| CI is green on an empty test suite | **Local equivalent passes:** `ruff check`, `mypy app` and `pytest tests` (5 smoke tests). The workflow has not run on GitHub: this folder has no remote. `git init` is done and the work is committed locally (see `Docs/status.md`). Local check on 2026-12-07: `ruff` clean, `mypy app` clean, 137 tests passed + 1 expected failure. |
| Inventory table filled in, MCP tool names known | **Open.** Needs the answers in §3. |
