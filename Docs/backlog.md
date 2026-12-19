# Backlog: next steps, queued for later

> **Update 2026-12-19:** B1 (product, mf-collection1, nfo, indices, ipo hubs) and B2 (Motilal Oswal, Axis, Mirae; LIC and Canara block AI crawlers in robots.txt, HDFC and Nippon refuse access, all left alone) are **done**: corpus about 145 MB, 11,419 documents. D1-D5 are **done** (D5 is the `APP_TROUBLE` route). Phases 10, 12 (kit) and 13 (README, demo script) are done. **Not indexed yet:** the Motilal, Axis and Mirae documents are in `data/corpus/` (tier 1) but not in the retrieval index: about 55 MB of text is roughly 60,000 chunks, about 2 hours of embedding on this laptop, and the committed bundle would grow from 47 MB to about 95 MB (GitHub warns above 50 MB per file and blocks above 100 MB: use Git LFS or a release asset first). B3 (more SEBI/AMFI), B4 (Franklin/ICICI headless), B5 (synthetic Q&A) and C1 (App Store reviews) were not done.
>
> **Written:** 2026-12-07 · **Companion to:** `Docs/status.md` (what is done) · Nothing below has been started unless it says so.
> **Rule for every item:** respect `robots.txt`, never use `/v1/api/*`, never evade a 403/530, tag every document with a tier, redact PII, and never let tier 3 or synthetic text be cited.
> **Approval column:** `go` = already approved or inside an approved task. `approved 2026-12-07` = the owner approved it in a later message. `n/a` = the plan is to skip it, so no approval is needed.

## A. Groww data that exists online and is not collected yet

Surveyed 2026-12-07 from the sitemaps that `groww.in/robots.txt` lists. URL counts are from the sitemaps; sizes are **not measured**.

| Sitemap | URLs | What it is | Value for the support bot | Plan | Approval |
|---|---|---|---|---|---|
| `product-sitemap.xml` | 14 | Product pages (MTF, etc.) | **High**: first-party product explanations | Crawl, tier 2 | go |
| `mf-collection1.xml` | 129 | MF hubs: AMC list, categories, collections | **Medium**: category and AMC explanations; our MF crawl used `mf-sitemap.xml` only | Crawl, dedupe against `groww-mf`, tier 2 | go |
| `nfo-sitemap.xml` | 17 | New fund offers | Medium (current NFOs only, dated) | Crawl, tier 2, mark as time-sensitive | go |
| `indices-sitemap.xml` | 41 | Index pages (Nifty etc.) | Low–medium (concept text, mostly live data) | Crawl hubs only | **approved 2026-12-07** |
| `trade-api-sitemap.xml` | 4 | Developer API docs | Low (not retail customer support) | Skip unless asked | n/a: skipped by design (say so if you want it crawled) |
| `ipo-sitemap.xml` | 1,276 | `/ipo`, `/ipo/closed` hubs plus one page per IPO | Medium for the hubs; per-IPO pages are dated facts | Crawl the 2–3 hub pages plus a recent-IPO sample | **approved 2026-12-07** |
| `etfs-sitemap.xml` | 373 | One page per ETF | Low–medium (instrument data) | Sample only | **approved 2026-12-07** |
| `pms-sitemap.xml` | 556 | PMS strategies | Low | Skip | n/a: skipped by design (say so if you want it crawled) |
| `futures-sitemap.xml` | 188 | Per-contract pages | Low | Skip | n/a: skipped by design (say so if you want it crawled) |
| `stocks-sitemap.xml` | 4,585 | One page per stock | **Low**: live prices and company data, no FAQ value, goes stale fast | Skip | n/a: skipped by design (say so if you want it crawled) |
| `us-stocks-sitemap.xml` | 3,895 | One page per US stock | Low | Skip | n/a: skipped by design (say so if you want it crawled) |
| `bonds-sitemap.xml` | 7,384 | One page per bond | Low | Skip | n/a: skipped by design (say so if you want it crawled) |
| `*-charts`, `*-financial`, `*-share-holding`, `*-peer-comparison`, `*-sectors`, `commodity-*` | n/a | Market-data pages | None for FAQ | Skip | n/a |

**Recommendation:** do `product`, `mf-collection1` and `nfo` first (about 160 pages). The big per-instrument sitemaps (stocks, bonds, US stocks) could add tens of MB, but it is mostly dated price and company data. It would hit the 100 MB number without improving answers and would dilute retrieval, so I would not add them.

**Already collected, for reference:** blog, glossary, calculators, mutual-fund scheme pages, help centre (827 of 956), `/p/` learning pages, `/trust-and-safety`, the blog FAQ articles.
**Known gaps that cannot be closed here:** 129 empty help-article shells; the answers on `/help/most-asked` (behind the disallowed `/v1/api/*`). Fix only by owner-pasted text.

## B. Reaching 100 MB of real data (currently 91.3 MB)

| # | Step | Why | Approval |
|---|---|---|---|
| B1 | Section A `go` items (`product`, `mf-collection1`, `nfo`) | Small but relevant | go |
| B2 | Read `robots.txt`, then crawl more AMC sites: Nippon, Mirae, Axis, DSP, Motilal Oswal (Axis has AI-bot rules: verify first) | Real official data, a few MB each; most likely way past 100 MB | go |
| B3 | Check SEBI investor and AMFI sections not yet covered | Tier 1, citable | go |
| B4 | Franklin and ICICI via headless Edge (`playwright-core`) | Both are JS shells; per-site work, low payoff | **approved 2026-12-07** |
| B5 | Synthetic Q&A from tier 1–2 text, tagged tier 3 and kept in its own file | Quick size, never citable | **approved 2026-12-07** |

## C. Reviews

| # | Step | Approval |
|---|---|---|
| C1 | **App Store reviews:** add `--store ios` to `collect_reviews.py` using Apple's public RSS feed (app ID 1404871703, India). Capped at the latest 500 reviews (about 3 months, about 40 a week); a separate CSV with a `store` column; same PII, Hindi, Hinglish and emoji rules. Record in the docs as an extension to the Play-Store-only scope. | **approved 2026-12-07** |
| C2 | Copy one chosen week to `data/seed/reviews.csv` (redacted seed) | go |
| C3 | Weekly-loop prototype on the reviews: keep `bge-small`; add extractive and keyword steps because clustering of short reviews is weak (silhouette about 0.05) | go |

## D. Quality and evaluation

| # | Step | Approval |
|---|---|---|
| D1 | Mine about 200 real questions (help titles, FAQ headings from Kotak/UTI/mutual-funds-sahihai, review themes); rank by review demand; map each to its best article and list the ones with no answer | go |
| D2 | Relabel the 48 eval questions to the route labels in `eval.md` §4 and grow the set | go |
| D3 | Corpus pass: dedupe by content hash; run the Phase 1 redactor over every corpus file | go |
| D4 | Fix the 3 known retrieval misses (SEBI SCORES, SEBI categories, stamp duty): section-aware chunking or a boost for short authoritative pages | go |
| D5 | Deterministic "app not working / can't log in" reply in the answer layer (update, restart, contact support link) | go |

## E. Implementation phases (`implementation.md`)

| # | Step | State |
|---|---|---|
| E1 | Phase 2: database, job queue, scheduler | **Built**, verified on SQLite and PostgreSQL 16 (embedded); Docker itself unrun |
| E2 | Phase 3: retrieval + allowlist | **Built**; allowlist is a dev fallback until the M1 list arrives |
| E3 | Phases 4-6: LLM wrapper, response loop, weekly loop | **Built** with a scripted model; live run needs an API key |
| E4 | Phase 7: approval gate, MCP executor | **Built** in mock mode; live needs the M2 tool schemas |
| E5 | Phase 8, 9, 11: loop connection, API/auth, evals | **Built** |
| E5b | Phases 10, 12, 13: frontend, deployment, demo | Not started |
| E6 | First real `docker compose up` and a first CI run on GitHub | Docker installed; a GitHub remote |

## F. Owner input still needed

1. The 5 HDFC scheme URLs, and which sources were in Milestone 1.
2. The Google Docs and Gmail MCP servers' tool names and argument schemas.
3. ~~A yes or no on each `needs OK` row~~: **done 2026-12-07**, all were approved (see the Approval columns).
4. Optionally the answer to "How can I change my SIP date or amount?" pasted from the app.
5. A GitHub remote, if you want the repository pushed.
6. Whether a git identity should replace the placeholder author on the first commit.

## G. Suggested order when work resumes

D1 and D3 are **done** (2026-12-07). Next: B1 → B2 → C1 → C2, D5, then the frontend (Phase 10) and deployment (Phase 12).
