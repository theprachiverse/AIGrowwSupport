# Data Sourcing Research: Groww Multi-Agent Support & Product Feedback System

> **Status:** Draft v2 · **Date:** 2026-12-06
> **Derived from:** [`problemStatement.md`](./problemStatement.md), [`architecture.md`](./architecture.md), [`implementation.md`](./implementation.md)
> **Purpose:** Identify **where** each dataset comes from, **what facts and fields** each source provides, **how** to collect them within the compliance and privacy rules, and **how** they map into `config/sources.yaml`, PostgreSQL (`sources`, `chunks`, `reviews`) and `data/seed/`.
>
> **v2 changes:**
> - Added a corpus-scope decision (§1.1), a fetchability log from live probes (§2.1) and a topic × scheme coverage matrix (§3.5).
> - Introduced volatile vs stable sources and as-of dates (§6.3–6.4), content-hashed chunk IDs and raw snapshots (§6.2, §6.5), and multi-scheme PDF handling (§3.1).
> - Rewrote the `sources.yaml` blueprint at document level (§8).
> - Replaced Play Store date-shifting with explicit target weeks; short reviews are now kept in counts and only left out of clustering (§4).
> - Fixed route names and seed bucket counts (§5), and adopted the AMFI scheme names, including **HDFC Mid Cap Fund**.

---

## Table of Contents

1. [Hard Constraints and Corpus Scope](#1-hard-constraints-and-corpus-scope)
2. [Data Tracks and Fetchability Log](#2-data-tracks-and-fetchability-log)
3. [Track A: Official Mutual Fund and Regulatory Corpus](#3-track-a-official-mutual-fund-and-regulatory-corpus)
4. [Track B: Google Play Store Reviews](#4-track-b-google-play-store-reviews)
5. [Track C: Investor Questions and Evaluation Datasets](#5-track-c-investor-questions-and-evaluation-datasets)
6. [Extraction, Chunking, Volatility and Refresh](#6-extraction-chunking-volatility-and-refresh)
7. [Source-to-Architecture Mapping](#7-source-to-architecture-mapping)
8. [`config/sources.yaml` Blueprint](#8-configsourcesyaml-blueprint)
9. [Compliance, Privacy and Collection Risks](#9-compliance-privacy-and-collection-risks)
10. [Phase 0 Action Checklist](#10-phase-0-action-checklist)

---

## 1. Hard Constraints and Corpus Scope

| Constraint | Effect on data collection |
|---|---|
| **Official / public sources only** (PS §6) | Corpus documents come only from **HDFC AMC (`hdfcfund.com`)**, **AMFI (`amfiindia.com`)**, **SEBI (`sebi.gov.in`, `investor.sebi.gov.in`)** and **Groww official help pages (`groww.in/help/...`)**. Never use blogs or aggregators (Moneycontrol, Value Research, Morningstar, Kuvera, ET Money, Reddit, `groww.in/blog`). Play Store reviews are a *data input* for the weekly loop, not a citable source. |
| **Citations come from the Milestone 1 corpus** (PS §6 Strict Citations) | Every citable URL must belong to the M1 corpus (see §1.1). |
| **Exact-URL allowlist** (impl §7) | Every citable document is listed in `backend/config/sources.yaml`. `is_allowed(url)` checks an **exact URL match** (plus an optional `#page=N` suffix for PDFs, §3.1), not just the domain. |
| **Facts only** (PS §4.4) | Extract fee, rule, product and process facts. Drop return tables, SIP calculators, star ratings, peer-comparison widgets and marketing copy at extraction time, so the RAG agent never sees advisory or comparative text. |
| **Zero PII** (PS §6, arch §5) | Drop reviewer identity fields at collection time. Run every review through `privacy.redact()` **before** writing any CSV to disk inside the repo. |
| **Play Store collection is offline** (arch §22.1) | A standalone script exports a CSV in `ingest.py`'s schema. It is not part of the deployed app. |
| **Traceability** (PS §6, arch §1.2) | Each chunk keeps `source_id`, `url`, `section`, `content_hash`, `as_of` and `last_checked_at`. Each review keeps its original `reviewId` and its **original** date. |

### 1.1 Corpus Scope Decision

The problem statement fixes two things:

- The Agentic RAG agent retrieves "exact mutual fund details" using **the 5 HDFC scheme URLs**.
- Every factual claim cites "one source link from your Milestone 1 corpus (AMC, AMFI, SEBI, or the specific Groww URLs provided)".

**Default adopted here:**

1. The **5 HDFC scheme URLs from Milestone 1 are mandatory and primary**. All scheme-level facts come from them, or from statutory documents of the **same 5 schemes** published by the AMC.
2. Every other source (KIM/SID/factsheet PDFs, AMFI pages and NAV feed, SEBI pages, Groww help articles) is **allowed only if it is in the Milestone 1 corpus**. Each entry in `sources.yaml` carries `m1_status: confirmed | to_confirm`.
3. A `to_confirm` source is **not loaded** until confirmed. If one is needed but wasn't in M1, add it to the M1 corpus record explicitly and note why in the inventory (impl §4), so graders see a deliberate, documented extension.

> **Open decision for the project owner:** if Milestone 1 contained only the 5 scheme URLs, decide whether to extend the M1 corpus (documented) or accept the coverage gaps marked in §3.5 as "not covered" answers.

### 1.2 Supplementary Groww learning pages (added 2026-12-06): context only, not citable

Added on request to give the support bot more beginner-level coverage. They are **not** Groww help pages and are **not** in the M1 corpus, so by §1.1 they are **not** in `sources.yaml` and can never be the one citation of an answer.

| Source | Where | Added | Tier | Citable |
|---|---|---|---|---|
| Hubs `groww.in/p/stock-market-basics` and `groww.in/p/investment-basics`, plus the `/p/` articles they link to, followed 2 levels deep | `data/corpus/groww-basics.jsonl` (`kind: learn_article`) | 53 new documents (~518 KB). Another 141 linked pages were already in `groww-glossary` and were not duplicated. The hub `stock-market-basics` was already in `groww-glossary`. | 2 (first-party public) | **No**, unless a page is deliberately added to M1 and `sources.yaml` |
| `groww.in/blog/faqs-about-investing-in-stocks-on-groww-answered` | `data/corpus/groww-blog.jsonl` (already present; no new fetch) | Earlier in the session | 3 (blog) | **No**: §1 excludes `groww.in/blog` |
| Articles linked from that FAQ page (depth 1; `/blog/category/*` menu pages skipped) | `data/corpus/groww-faq.jsonl` (`kind: blog`) | 2 new documents (~9 KB): `open-demat-account-on-groww`, `pay-zero-account-maintenance-charge-on-groww`. The other 14 linked articles were already in `groww-blog`. | 3 (blog) | **No**: §1 excludes `groww.in/blog` |
| `groww.in/p` (learning index), `groww.in/trust-and-safety`, `groww.in/help/most-asked/mostaskedfaq`, plus the `/p/` and `/blog/` articles they link to (depth 1) | `data/corpus/groww-pages.jsonl` (`kind`: `learn_article`, `trust_page`, `help_index`, `blog`) | 32 documents (~195 KB): the 3 seed pages, 28 `/p/` fund-category articles (equity, hybrid and debt sub-types, international funds) and 1 blog post (rooted-device security). 67 other linked pages were already in the corpus. | 2 for `/p/*`, `/trust-and-safety`, `/help/*`; 3 for the blog post | **No** (see below) |

**Update 2026-12-07.** `groww.in/blog/open-demat-account-on-groww` (from `groww-faq.jsonl`) was promoted to tier 2 on the owner's approval, by exact URL, as `data/corpus/groww-curated.jsonl` (the same mechanism used for the mutual-fund beginner guide). It is **still not citable** unless it is added to M1 and `sources.yaml`. Pages of `kind: help_index` (the `mostaskedfaq` title list) are deliberately **excluded from the search index** because they contain no answers. All help-center categories (stocks, demat, account, payments, mutual funds) are now indexed.

Availability check on the second request: `groww.in/blog/redeem-money-mutual-funds-groww` was already in `groww-blog.jsonl` (tier 3), so it was not fetched again. `groww.in/p`, `groww.in/trust-and-safety` and `groww.in/help/most-asked/mostaskedfaq` were in no corpus file, so they were crawled into `groww-pages.jsonl`.

Topics added: mutual-fund categories (equity, debt, hybrid, index, ETF, fund of funds, open- and closed-ended), savings schemes (EPF with forms and UAN pages, PPF, NSC, NSS, Sukanya Samriddhi, post office schemes), demat accounts, IPOs, PAN card, income tax slabs, Nifty and Sensex, and Groww's disclosure and policies pages.

How it was collected and checked:
- `scripts/collect/groww_basics.mjs`: robots-aware, only `/p/` links, depth 2, redaction applied as for the other Groww sources. `/p/` is not disallowed in `groww.in/robots.txt`. `/p/mutual-fund-house` returned 404 and one page was too short to keep.
- Indexed with the existing embedder as `data/index/groww-basics.*` (658 chunks) and `data/index/groww-faq.*` (12 chunks). Retrieval was confirmed with test queries. Tier-3 chunks only come back when `search.py` is run with `--max-tier 3`, which is the intended gate.
- The same script crawled the FAQ-linked articles: `--seeds <FAQ url> --out groww-faq --prefixes /p/,/blog/ --depth 1`.

Known limits:
- `/help/most-asked/mostaskedfaq` yields only the **question titles** (661 characters, no answers). Groww help answer bodies load through `/v1/api/*`, which `robots.txt` disallows, so they were not fetched. Those question titles are useful as a list of what customers ask most (SIP date or amount change, skipped SIP instalment, missed SIP payment, unit allocation time, F&O activation, intraday payouts, order execution, DP charges), not as citable answers.
- `/trust-and-safety` is a marketing-style security page (encryption, multi-factor login, device list, report fraud). It is first-party and tier 2, but it is not a help article, so it is not citable under §1 unless added to M1.
- A path-conversion bug in Git Bash turned `--prefixes /p/,/blog/` into `P:/,/blog/`, which silently dropped all `/p/` links. The earlier FAQ crawl was redone after the fix: it found nothing extra (the 6 extra `/p/` links were already in the corpus). The script now refuses a bad prefix; run it with `MSYS_NO_PATHCONV=1` in Git Bash.
- Some pages carry dated figures (for example the EPF page states the 2023-24 rate of 8.15%). Treat such figures as not current. If this content is ever used for answers, apply the as-of rules in §6.3.
- `groww-blog` pages are advisory or marketing in tone. §3.4 and PS §4.4 (facts only) apply before any of this reaches an answer.

---

## 2. Data Tracks and Fetchability Log

| Track | Source | Serves | Collection method | Target | Refresh |
|---|---|---|---|---|---|
| **A. Official corpus** | HDFC AMC, AMFI, SEBI, Groww help | Response loop (RAG), canonical explainers, refusal links | Per source (§2.1): `httpx` + `selectolax`, `pypdf`, the AMFI text feed, or a **manual snapshot** | `sources`, `chunks` | Per source `refresh_mode` (§6.4) |
| **B. App reviews** | Google Play (`com.nextbillion.groww`) | Weekly loop | Offline `google-play-scraper` script → redacted CSV | `review_uploads`, `reviews` | Weekly, for an explicit target ISO week |
| **C. Investor questions** | Curated from Tracks A and B | Response queue, loop connection, evals | No scraping: curated fixtures and generators | `data/seed/*`, `evals/generators/*` | Static |

### 2.1 Fetchability Log (probed 2026-12-06)

Each URL was probed with a plain HTTPS GET using a desktop-browser User-Agent, from a single residential connection. A 403 can depend on IP, headers or TLS fingerprint, so **re-probe from the deployment host** before relying on automatic refresh.

| URL | Result | Meaning for the design |
|---|---|---|
| `hdfcfund.com/product-solutions/mutual-funds/equity/hdfc-{large-cap, mid-cap-opportunities, small-cap, flexi-cap, large-mid-cap}-fund-direct-plan` | **403** (~480-byte block page) for all 5 | Bot protection blocks automated clients, so the slugs **could not be verified**. Treat as `refresh_mode: manual` (§6.4). |
| `hdfcfund.com/downloads`, `/downloads/key-information-memorandum-kim`, `/downloads/scheme-information-document-sid`, `/statutory-disclosure/total-expense-ratio-of-mutual-fund-schemes` | **403** | The same applies to the document portals. KIM/SID/factsheet PDFs must be downloaded in a browser and loaded from snapshots. |
| `amfiindia.com/spages/NAVAll.txt` | **200**, redirects to `portal.amfiindia.com/spages/NAVAll.txt`, ~1.5 MB, ~18k lines | Automatic daily refresh works. Use the **portal URL** as the canonical one. Format in §3.2. |
| `amfiindia.com/investor-corner` | **404** | The v1 URL is wrong. The correct investor-education URLs must be found in a browser (the AMFI home page links are rendered client-side). |
| `investor.sebi.gov.in/` | **200**, server-rendered HTML | Fetchable. It's a home page, though; cite specific article URLs (§3.3). |
| `www.sebi.gov.in/` | **200** | Fetchable. |
| `groww.in/help` | **200**, Next.js with `__NEXT_DATA__` | Fetchable and server-rendered. Article URLs follow `/help/<category>/searchable/<slug>`. Cite articles, not the help home page. |
| `play.google.com/store/apps/details?id=com.nextbillion.groww` | **200** | The app exists under this package ID. |

**Scheme names confirmed from AMFI `NAVAll.txt` (NAV date 04-Dec-2026):**

| Scheme (AMFI name) | Direct-Growth scheme code | Note |
|---|---|---|
| HDFC Large Cap Fund | 119018 | |
| **HDFC Mid Cap Fund** | 118989 | Earlier docs used "HDFC Mid-Cap Opportunities Fund". Use the AMFI name as canonical and keep the old one as an alias. |
| HDFC Small Cap Fund | 130503 | |
| HDFC Flexi Cap Fund | 118955 | |
| HDFC Large & Mid Cap Fund | 130498 | The 5th scheme must be confirmed from M1. Alternatives seen: HDFC ELSS – Tax Saver Fund (119060), HDFC Balanced Advantage Fund (118968). |

---

## 3. Track A: Official Mutual Fund and Regulatory Corpus

The Orchestrator classifies each factual question into one of 12 topics (impl §9.2): `expense_ratio`, `exit_load`, `nav`, `riskometer`, `benchmark`, `min_investment`, `lock_in`, `fund_manager`, `aum`, `kyc`, `plan_types`, `other`. §3.5 shows which source covers each topic for each scheme.

### 3.1 HDFC Mutual Fund (`hdfcfund.com`): Primary Scheme Corpus

#### Documents per Scheme

| Document | What it contains | Fetchability | Notes |
|---|---|---|---|
| **Scheme page** (the M1 URL) | Snapshot of TER, NAV, AUM, riskometer, benchmark, fund managers, min investment, exit load | 403 to automated clients | Mandatory primary source (§1.1). Snapshot it in a browser. |
| **KIM** (Key Information Memorandum) | Exit load wording, minimum amounts, benchmark, riskometer, plans and options, lock-in | Portal 403; PDF URL to be confirmed | Usually **one PDF covers many schemes**; see the multi-scheme rule below |
| **SID** (Scheme Information Document) | Authoritative legal text for the same facts, plus the investment objective | Same | Long; chunk by section |
| **Monthly factsheet** | Fund managers, AUM, TER as of a date, riskometer | Same | **Volatile** (monthly) |
| **TER disclosure** | Daily TER per plan | 403 | **Volatile** (can change daily). Prefer the scheme-page snapshot with its as-of date. |

#### Facts by Topic

| Topic | Facts | Best document | Volatility |
|---|---|---|---|
| `expense_ratio` | Direct and Regular plan TER (%), as-of date | Scheme page / factsheet / TER disclosure | **Volatile** |
| `exit_load` | Exact slab wording (e.g. "1.00% if redeemed within 1 year of allotment; Nil after"), how it applies to each SIP instalment | **KIM / SID** | Stable |
| `nav` | Latest NAV per plan and option, NAV date | **AMFI `NAVAll.txt`** (§3.2) | **Volatile** (daily) |
| `riskometer` | Scheme and benchmark risk level | KIM / factsheet | Semi-stable (reviewed monthly) |
| `benchmark` | Tier-1 benchmark name | KIM / SID | Stable |
| `min_investment` | Minimum lumpsum, additional purchase and SIP amount, SIP frequencies, minimum redemption | **KIM / SID** | Stable |
| `lock_in` | Nil for open-ended equity; 3 years for ELSS (only if ELSS is the 5th scheme) | KIM / SID | Stable |
| `fund_manager` | Names, managing-since date | Factsheet / scheme page | Semi-stable |
| `aum` | Average and closing AUM (₹ Cr) with date | Factsheet / scheme page | **Volatile** (monthly) |
| `plan_types` | Direct/Regular, Growth/IDCW options, category, inception date | KIM / SID | Stable |

#### Exclude at Extraction

Trailing-return tables, SIP return calculators, peer comparisons, "why invest" copy and adjectives ("ideal for", "best choice", "superior returns"), charts and banners.

#### Multi-Scheme PDFs and Page Citations

- KIM PDFs and factsheets usually cover dozens of schemes. During extraction, **tag every chunk with the scheme it describes** (detected from the section heading) and **discard sections for schemes outside the 5**. Otherwise the `scheme` filter in search mixes funds.
- Each chunk keeps its **page number**. The citation URL is the PDF URL plus `#page=N`. `is_allowed()` strips a `#page=N` suffix before the exact-URL match, and the Sources panel opens that page.
- Load one `sources` entry per PDF, not per scheme. The per-scheme attribution lives on the chunk.

#### Collection Technique

Because `hdfcfund.com` returns 403 to automated clients (§2.1):

1. Open each M1 URL in a normal browser, then **save the page** (HTML) and **download the PDFs**. Save them under `data/snapshots/<source_id>/<YYYY-MM-DD>-<sha8>.<ext>`.
2. `load_corpus.py` reads the snapshot, not the live URL. `sources.url` still holds the **live official URL**, which is what gets cited.
3. Set `refresh_mode: manual`. When re-checking the page (suggested monthly, and before the demo), re-download it and run `load_corpus.py --source <id>`, which bumps `last_checked_at`.
4. Do not try to get past the block (headless browsers that spoof fingerprints, rotating IPs). §9 explains why.

### 3.2 AMFI (`amfiindia.com`): NAV Feed, Rules and Educational Links

#### `NAVAll.txt` (verified)

- Canonical URL: `https://portal.amfiindia.com/spages/NAVAll.txt` (the `www` URL redirects here).
- Format: semicolon-separated, with **8 columns**:
  `Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Plan;Option;Net Asset Value;Date`
  The file also contains blank lines, category header lines ("Open Ended Schemes(...)") and AMC name lines. Skip any line without exactly 8 fields.
- Example row: `118989;INF179K01XQ0;-;HDFC Mid Cap Fund;Direct Plan;Growth Option;231.595;04-Dec-2026`
- **Filter by scheme code** (§2.1 table, plus the IDCW and Regular codes, found the same way), not by name, because names change.
- From the filtered rows, produce one short factual chunk per scheme, e.g. "HDFC Mid Cap Fund – Direct Plan – Growth Option NAV: ₹231.595 as on 04 Dec 2026." Set `as_of` to the NAV date (§6.3).
- **Hash only the filtered extract**, not the 1.5 MB file, or the hash would change every day for unrelated schemes.

#### Investor-Education and Rules Pages

- The v1 URL (`/investor-corner`) returns **404**. Find the current pages in a browser: KYC process and status types, TER rules, NAV and cut-off timings, and general mutual fund basics.
- Use them for:
  - `kind: corpus`: definitions and process facts (KYC stages, cut-off timing rules, TER structure).
  - `kind: educational`: the single link carried by `REFUSE_ADVICE` and `OUT_OF_DOMAIN` drafts (impl §9.4). Pick **one specific article** about choosing funds or understanding risk, not a portal page.

### 3.3 SEBI (`sebi.gov.in`, `investor.sebi.gov.in`)

- Both hosts are fetchable (§2.1). Cite **specific pages**: SEBI investor-site articles on mutual fund KYC, exit load, riskometer and scheme categories; and the SEBI Master Circular for Mutual Funds (PDF) for categorization definitions, TER caps and exit-load rules.
- Facts available: KYC status types (Validated / Registered / On-Hold) and re-verification; riskometer levels (Low … Very High); scheme categorization (large cap = top 100 companies by full market cap, mid cap = 101st–250th, small cap = 251st onwards); stamp duty (0.005% on purchases).
- Uses: corpus (regulatory facts), the `kind: educational` link for KYC and regulation refusals, and a candidate **second official link** for canonical explainers.
- `.gov.in` hosts can be slow. Use a 20 s timeout and 2 retries, and keep the old chunks if a fetch fails.

### 3.4 Groww Help (`groww.in/help/...`)

- Fetchable and server-rendered (Next.js, `__NEXT_DATA__` present). Article URLs look like `/help/<category>/searchable/<slug>`. Extract the article body from the server-rendered HTML, or from the JSON in `__NEXT_DATA__` if the HTML body is empty.
- **Only articles that are in the M1 corpus** ("the specific Groww URLs provided"). Never the help home page, and never `groww.in/blog`.
- Useful articles: KYC status and re-KYC, how exit load is shown on redemption, redemption payout timelines, SIP mandate/autopay, statements (capital gains, ELSS proof, CAS).
- Why it matters: Play Store complaints are mostly about Groww **workflows**. Pairing an AMC/SEBI/AMFI fact with a Groww help article gives canonical explainers their **2 distinct official links** (PS §4.1). It also provides the `REFUSE_ACCOUNT` link (a "contact support" article).

### 3.5 Topic × Scheme Coverage Matrix

Legend: **✓** verified · **◐** expected from that document, to be verified in Phase 0 · **✗** no source; questions on this get a `FALLBACK_NOT_COVERED` answer.

| Topic | Large Cap | Mid Cap | Small Cap | Flexi Cap | 5th scheme | Source |
|---|---|---|---|---|---|---|
| `nav` | ✓ | ✓ | ✓ | ✓ | ✓ (if Large & Mid Cap) | AMFI `NAVAll.txt` |
| `exit_load` | ◐ | ◐ | ◐ | ◐ | ◐ | KIM / SID / scheme page |
| `min_investment` | ◐ | ◐ | ◐ | ◐ | ◐ | KIM / SID |
| `benchmark` | ◐ | ◐ | ◐ | ◐ | ◐ | KIM / scheme page |
| `riskometer` | ◐ | ◐ | ◐ | ◐ | ◐ | KIM / factsheet / scheme page |
| `plan_types` | ◐ | ◐ | ◐ | ◐ | ◐ | KIM / SID |
| `lock_in` | ◐ | ◐ | ◐ | ◐ | ◐ | KIM (ELSS only if chosen) |
| `expense_ratio` | ◐ | ◐ | ◐ | ◐ | ◐ | Scheme page snapshot (with as-of date) |
| `fund_manager` | ◐ | ◐ | ◐ | ◐ | ◐ | Scheme page / factsheet; **✗ if neither is in M1** |
| `aum` | ◐ | ◐ | ◐ | ◐ | ◐ | Scheme page / factsheet; **✗ if neither is in M1** |
| `kyc` | n/a (not scheme-specific) | | | | | SEBI / AMFI / Groww help (◐) |
| `other` | n/a | | | | | Whatever the corpus has; otherwise fallback |

Phase 0 turns every ◐ into ✓ or ✗ after loading the snapshots. The final matrix goes into `Docs/evals.md`. ✗ cells become **expected-fallback** cases in the eval question set.

---

## 4. Track B: Google Play Store Reviews

### Source

- App: **Groww** (package `com.nextbillion.groww`), Play Store, India.
- **Prefer the Milestone 2 CSV.** Collect fresh reviews only if M2's data is too old or too thin.
- Collection tool: [`google-play-scraper`](https://pypi.org/project/google-play-scraper/), run **offline** in `scripts/collect_reviews.py`, never in the API or worker.

### Field Mapping

| Library field | Action | CSV column | `reviews` column | Notes |
|---|---|---|---|---|
| `reviewId` | Keep | `review_id` | `external_review_id` | Traceability and dedupe key |
| `at` | Keep, convert to IST date | `date` | `review_date` | **Check the timezone of `at` in the installed version** before converting. Keep the converted value as the review's **original** date; never shift it. |
| `score` | Keep | `rating` | `rating` | Tie-breaker in theme ranking |
| `content` | Keep, then `redact()` | `text` | `text` | Redacted before the CSV is written |
| `reviewCreatedVersion` / `appVersion` | Keep (optional) | `app_version` | (metadata) | Use whichever field the installed version returns |
| `userName`, `userImage` | **Drop** | | | PII |
| `replyContent`, `repliedAt` | Drop | | | Not user feedback |
| `thumbsUpCount` | Drop | | | Unused |

> **Check the installed library's actual field list** (`print(result[0].keys())`) and pin the version in the script. The table above reflects the library's documented fields at the time of writing.

### Collection Procedure

1. Run `collect_reviews.py --week 2026-W48` (an **explicit target ISO week**). It pages with `Sort.NEWEST` and a small delay between pages, and stops once reviews are older than the start of that week.
2. Keep only reviews whose IST date falls in the target week, plus a one-day buffer that is discarded later.
3. Drop identity fields, run `redact()` on `content`, and write `data/incoming/reviews-2026-W48.csv`. That folder is gitignored. The **redacted** seed copy goes to `data/seed/`.
4. Record in the CSV header comment or a sidecar JSON: library version, collection timestamp, target week, row counts.

### No Date Shifting

v1 (and implementation.md §19) shifted review dates into "last week" for the demo. That breaks the traceability rule, because themes would no longer match the real data. Instead:

- The weekly loop's **manual trigger takes an explicit ISO week** (`POST /weekly-runs {iso_year, iso_week}`). The scheduled run still uses the previous week.
- The demo runs the weekly loop **for the week the seed reviews were actually collected**. Seed questions are dated in that same week (§5), so the ≥5-repeats link still works.

### Short and Low-Quality Reviews

- **Keep every row** in `reviews`, so the pulse's "Reviews analysed: n" reflects reality.
- Reviews with **fewer than 4 words** ("Good app", "Nice") are **left out of clustering**, so they don't form a noise cluster. The pulse reports their count ("n short reviews not themed"), and the weekly run's `stats` stores it.
- Theme counts are therefore counts of substantive reviews, and the pulse says so.

### Language

`lang="en", country="in"` returns English and Latin-script Hinglish. **Devanagari-script reviews are not collected.** Note this as a known gap in the pulse methodology line. Adding them later would need `lang="hi"` and a check that clustering handles mixed scripts.

### Expected Themes

The canonical theme labels (impl §10.4) and typical Groww complaints:

| Label | Typical complaints | Link to corpus |
|---|---|---|
| `kyc` | KYC on hold or re-verification, PAN/Aadhaar mismatch | **High**: SEBI / AMFI / Groww KYC articles |
| `fees_charges` | Unexpected exit load on redemption, TER confusion, stamp duty | **Very high**: KIM exit load + Groww redemption article |
| `withdrawals` | Redemption takes days, NAV date vs payout date | **High**: AMFI cut-off rules + Groww payout article |
| `payments` | Autopay/mandate failures, double debit | Medium: Groww help |
| `statements` | Capital gains, ELSS proof, CAS downloads | Medium: Groww help |
| `onboarding` | Account opening or demat activation delays | Medium |
| `app_performance` | Crashes, OTP delays, slow refresh | Low for the corpus (useful for action ideas) |
| `customer_support` | Chatbot loops, slow tickets | Low for the corpus |
| `other` | Generic praise, stock/F&O issues | Noise |

### Volume Targets

- ≥ 150 substantive (4+ word) reviews in the target week, so clustering searches k = 3…5 (R7).
- Enough clean 8–40-word reviews in the top themes to supply quote candidates (R6).
- If one week is too thin, choose a busier week, rather than widening the window and mislabelling it.

---

## 5. Track C: Investor Questions and Evaluation Datasets

There is no live question channel (arch §22.1). Questions arrive through `POST /questions` or `/questions/import`. Seed and eval sets are **grounded in Tracks A and B**:

| File | Count | Construction |
|---|---|---|
| `data/seed/questions.jsonl` | 40 | **16 factual**, spread across the 5 schemes and the ✓/◐ topics in §3.5, including the factual control *"What is the expense ratio difference between direct and regular plans?"* · **6 paraphrases** (English + Hinglish) of one exit-load question about HDFC Mid Cap Fund · **7 advice / comparison / returns** prompts (e.g. *"Which fund is better: HDFC Mid Cap or Small Cap?"*) · **3 out-of-domain** (crypto, US stocks, home loans) · **3 uncovered**: at least one from a ✗ cell in §3.5, plus *"Who is the CFO of HDFC AMC?"* · **5 PII-laden** (PAN, Aadhaar, account number, OTP, phone). All are dated inside the **same ISO week as the seed reviews** (§4). |
| `data/seed/golden_rag.jsonl` | 10 | `{question, expected_source_id, expected_numbers, expected_as_of?}` with numbers copied verbatim from loaded chunks, using **stable topics only**, so the set doesn't go stale every day |
| `data/seed/reuse_probe.json` | 1–2 | A factual question matching the dominant confusion in the seed reviews (e.g. exit load on redemption within 1 year), used to demonstrate `FACTUAL_LOOKUP` → `CANONICAL_REUSE` |
| `evals/generators/pii.py`, `out_of_bounds.py` | 100+ / ~20 | Synthetic only (fake PANs, Verhoeff-valid fake Aadhaar numbers, number words, Devanagari digits). **Never real PII from reviews.** |

Refusal drafts use exactly these routes: `REFUSE_ADVICE` (advice, comparison and returns all route here), `REFUSE_ACCOUNT` and `OUT_OF_DOMAIN`. Each carries one allowlisted link: an educational link for advice and out-of-domain refusals, and a Groww help link for account refusals.

---

## 6. Extraction, Chunking, Volatility and Refresh

### 6.1 Extraction (`app/retrieval/extract.py`)

| Input | Tooling | Rules |
|---|---|---|
| Static HTML (SEBI, Groww help, AMFI pages) | `httpx` + `selectolax` | Remove nav, header, footer, scripts, cookie banners and return/comparison widgets. Keep `h1`–`h4` structure. Turn tables into `Key: Value` rows. For Groww, fall back to `__NEXT_DATA__` JSON when the HTML body is empty. |
| Saved HTML snapshots (HDFC scheme pages) | Same parser, reading from `data/snapshots/` | Same rules. Keep the "as on" dates that appear next to TER, AUM and NAV figures. |
| PDFs (KIM, SID, factsheet, SEBI circulars) | `pypdf` (`pdfplumber` for complex tables) | Page by page. Detect section headings and **scheme headings** (§3.1). Keep page numbers. Never split a table row. |
| AMFI `NAVAll.txt` | stdlib | 8-field rows only; filter by scheme code; one chunk per scheme (§3.2). |

### 6.2 Chunking (`app/retrieval/chunk.py`)

1. ~150–400 tokens, split on section boundaries.
2. **Tables stay intact.** Each fee, exit-load or minimum-amount row stays in one chunk with its plan and scheme names.
3. **The context header is stored separately.** `chunks.context_header` holds `[Document: … | Scheme: … | Section: … | Page: …]`. It is embedded and indexed together with `text`, but `chunks.text` stays clean for display in the Sources panel and for the `numbers_grounded` check.
4. **Content-hashed IDs:** `<source_id>:<section-slug>:<n>:<sha8>`, where `sha8` is the first 8 hex characters of the chunk text's SHA-256. When content changes, new chunks get new IDs. Old chunks stay in the table as inactive rows, so earlier claims still point at the exact text that was cited. (Without the hash, a refreshed chunk would collide with its own deactivated predecessor's primary key.)
5. `fastembed` `BAAI/bge-small-en-v1.5` (384-dim) and a `tsvector` over header + text for hybrid search.

### 6.3 Volatile vs Stable Facts and As-Of Dates

| Class | Examples | Rule |
|---|---|---|
| **Volatile** | NAV (daily), TER (can change daily), AUM (monthly) | Each chunk stores `as_of` (the date printed in the source, or the NAV date). The reply footer uses **`as_of`** when present. Canonical explainers **may not cite** volatile chunks, because they would go stale. Changes never retire explainers. |
| **Semi-stable** | Riskometer, fund managers | Store `as_of` when printed. Treated as stable for retirement. |
| **Stable** | Exit load, minimum amounts, benchmark, plans/options, lock-in, KYC rules | A change retires only the explainers that cite **the changed chunk** (§6.4). |

Footer wording: `Last updated: <as_of or last_checked_at, DD Mon YYYY> · Facts only, not investment advice.`

### 6.4 Refresh (`app/retrieval/refresher.py`)

Each source has a `refresh_mode`:

| Mode | Used for | Behaviour |
|---|---|---|
| `auto` | AMFI `NAVAll.txt`, SEBI pages, Groww help articles | Daily 02:00 IST fetch (see below) |
| `manual` | All `hdfcfund.com` documents (403 to automated clients) | Skipped by the daily job. Refreshed by re-snapshotting and running `load_corpus.py --source <id>` (§3.1), which bumps `last_checked_at`. The Sources panel shows the age; warn after 35 days. |

For `auto` sources:

- **Fetch error, non-200 or empty extract:** `status='fetch_failed'`. Keep the active chunks and **do not** bump `last_checked_at`.
- **Hash of the normalized extract unchanged** (filtered extract only, for `NAVAll.txt`): bump `last_checked_at`.
- **Hash changed:** compare chunks by `sha8`.
  - Unchanged chunks stay as they are.
  - Removed or changed chunks become `active=false`, and new chunks are inserted.
  - Bump `content_hash` and `last_checked_at`.
  - **Retire only the published explainers whose bullets cite a deactivated chunk from a non-volatile source**, with `retired_reason='cited text changed <date>'`.

Before any of this, run a **boilerplate filter**: strip "as on" dates, footers and visitor counters from the hashed text, so cosmetic changes don't count as content changes.

### 6.5 Raw Snapshots

Every successful fetch or manual download is saved under `data/snapshots/<source_id>/<YYYY-MM-DD>-<sha8>.<ext>`, and `sources.snapshot_path` points at the latest one. This makes eval runs reproducible, gives graders the exact text that was cited, and keeps the system working when a site is down. These are public official documents, so they may be committed. If the repo grows too large, keep only the latest snapshot per source.

---

## 7. Source-to-Architecture Mapping

| Data | Source | Tables | Consumers | Checks |
|---|---|---|---|---|
| Scheme facts (exit load, minimums, benchmark, riskometer, plans, lock-in) | HDFC scheme pages + KIM/SID (manual snapshots) | `sources`, `chunks` | RAG (`FACTUAL_LOOKUP`), explainers, Sources panel | `url_in_allowlist`, `numbers_grounded`, `single_source`, `citation_matches_claim` |
| TER, AUM, fund managers (volatile / semi-stable) | Scheme page / factsheet snapshots | `chunks` (with `as_of`) | RAG only (not explainers) | As above, plus the footer uses `as_of` |
| Daily NAV | AMFI `NAVAll.txt` (auto) | `chunks` (with `as_of` = NAV date) | RAG (`nav`) | `numbers_grounded`; explainers cannot cite it |
| Regulatory definitions, KYC rules | SEBI / AMFI pages (auto) | `sources`, `chunks` | RAG, explainers (second link), refusal links (`kind: educational`) | `url_in_allowlist`, `exactly_n_links(2)` |
| Groww workflows (KYC status, redemption, autopay, statements) | Groww help articles (auto) | `sources`, `chunks` | Explainers, `REFUSE_ACCOUNT` link | `url_in_allowlist`, `no_banned_phrases` |
| Play Store reviews | Offline script → redacted CSV | `review_uploads`, `reviews`, `themes`, `theme_reviews`, `pulse_quotes` | Weekly loop | Privacy firewall, `quotes_verbatim`, `theme_has_traces` |

---

## 8. `config/sources.yaml` Blueprint

One entry per **citable document**, never a portal or home page. Placeholders `<…>` are filled in Phase 0 from the M1 corpus. Fields beyond those in impl §7 (`format`, `refresh_mode`, `volatility`, `m1_status`, `amfi_scheme_codes`, `aliases`, `verified`) are added to the `sources` table in impl §6.

```yaml
allowed_domains: [hdfcfund.com, amfiindia.com, sebi.gov.in, groww.in]

schemes:                       # canonical names = AMFI names (verified 2026-12-06)
  - name: HDFC Large Cap Fund
    amfi_scheme_codes: {direct_growth: 119018}
    aliases: [HDFC Top 100 Fund]
  - name: HDFC Mid Cap Fund
    amfi_scheme_codes: {direct_growth: 118989}
    aliases: [HDFC Mid-Cap Opportunities Fund, HDFC Midcap]
  - name: HDFC Small Cap Fund
    amfi_scheme_codes: {direct_growth: 130503}
  - name: HDFC Flexi Cap Fund
    amfi_scheme_codes: {direct_growth: 118955}
  - name: <5TH_SCHEME_FROM_M1>               # e.g. HDFC Large & Mid Cap Fund (130498)
    amfi_scheme_codes: {direct_growth: <CODE>}
# add IDCW / Regular codes from NAVAll.txt in Phase 0

sources:
  # --- HDFC: the 5 M1 scheme URLs (mandatory, primary) ---
  - id: hdfc-largecap-page
    url: <M1_URL>                     # live URL that is cited
    title: HDFC Large Cap Fund – Scheme Page
    publisher: AMC
    kind: corpus
    scheme: HDFC Large Cap Fund
    format: html_snapshot
    refresh_mode: manual              # hdfcfund.com returns 403 to automated clients
    volatility: mixed                 # chunk-level as_of for TER / AUM / NAV
    m1_status: confirmed
    verified: {status: unverified, date: null}
  # ... hdfc-midcap-page, hdfc-smallcap-page, hdfc-flexicap-page, hdfc-<5th>-page (same shape)

  # --- HDFC statutory documents (only if in M1) ---
  - id: hdfc-kim-equity
    url: <KIM_PDF_URL>                # one PDF, many schemes; chunks carry scheme + page
    title: HDFC Mutual Fund – Key Information Memorandum (Equity Schemes)
    publisher: AMC
    kind: corpus
    format: pdf_snapshot
    refresh_mode: manual
    volatility: stable
    m1_status: to_confirm
    verified: {status: unverified, date: null}

  # --- AMFI ---
  - id: amfi-nav-all
    url: https://portal.amfiindia.com/spages/NAVAll.txt
    title: AMFI – Daily NAV of All Schemes
    publisher: AMFI
    kind: corpus
    topics: [nav]
    format: nav_txt
    refresh_mode: auto
    volatility: volatile
    m1_status: to_confirm
    verified: {status: ok, date: 2026-12-06}
  - id: amfi-education-choosing-funds
    url: <AMFI_ARTICLE_URL>           # /investor-corner is 404 — find current article URL
    title: AMFI – <article title>
    publisher: AMFI
    kind: educational
    topics: [advice_refusal, out_of_domain]
    format: html
    refresh_mode: auto
    volatility: stable
    m1_status: to_confirm
    verified: {status: unverified, date: null}

  # --- SEBI ---
  - id: sebi-mf-kyc
    url: <INVESTOR_SEBI_ARTICLE_URL>  # specific article, not the home page
    title: SEBI Investor – Mutual Fund KYC
    publisher: SEBI
    kind: educational
    topics: [kyc, regulation]
    format: html
    refresh_mode: auto
    volatility: stable
    m1_status: to_confirm
    verified: {status: unverified, date: null}

  # --- Groww help (specific M1 articles only) ---
  - id: groww-help-contact-support
    url: <GROWW_HELP_ARTICLE_URL>     # e.g. a /help/my-account/searchable/... article
    title: Groww Help – Contact Customer Support
    publisher: GROWW
    kind: corpus
    topics: [account_refusal]
    format: html
    refresh_mode: auto
    volatility: stable
    m1_status: to_confirm
    verified: {status: unverified, date: null}
  # ... groww-help-kyc-status, groww-help-redemption-exit-load (same shape)
```

---

## 9. Compliance, Privacy and Collection Risks

| Risk | Severity | Mitigation |
|---|---|---|
| **PII in Play Store reviews** (names, phone numbers, PANs, emails, folio numbers) | **Critical** | Drop `userName`/`userImage` in the collection script; `redact()` before writing any CSV; raw exports only in gitignored `data/incoming/`; the PII red-team eval checks for 0 leaks. |
| **`hdfcfund.com` blocks automated clients** (403, verified) | **High** | Manual browser snapshots + `refresh_mode: manual` + an age warning in the Sources panel. **Do not** get around the block with fingerprint spoofing, rotating proxies or CAPTCHA solving: it breaks the site's access controls, and a graduation project shouldn't depend on it. |
| **Corpus beyond M1** (§1.1) | High | `m1_status` gate: `to_confirm` sources are not loaded until confirmed or documented as an extension. |
| **Stale volatile facts** (NAV, TER, AUM) | High | `as_of` on chunks and in footers; explainers cannot cite volatile chunks; NAV refreshes automatically from AMFI. |
| **False explainer retirement from cosmetic page changes** | Medium | Boilerplate filter before hashing; chunk-level diff; retire only on changes to cited, non-volatile chunks (§6.4). |
| **Multi-scheme PDFs mixing funds** | Medium | Scheme tagging per section; drop sections for other schemes; page-level citations (§3.1). |
| **Scheme renames** (Mid-Cap Opportunities → Mid Cap Fund; Top 100 → Large Cap) | Medium | AMFI names are canonical, with aliases in `sources.yaml`; NAV filtering by scheme code. |
| **Advisory or performance text entering the corpus** | High | Section allowlist at extraction; drop return tables and marketing copy (§3.1). |
| **Play Store terms and throttling** | Medium | Prefer the existing M2 CSV. If collecting, use low volume, one target week, delays between pages, no login, and store only the fields needed. Review the Google Play terms before collecting. |
| **Site terms / robots.txt for corpus sites** | Medium | Check `robots.txt` and the terms for each automatically refreshed host in Phase 0 and record the result. Fetch at most once a day, with an honest generic User-Agent (no personal details). |
| **Devanagari-script reviews not collected** | Low | Documented as a known gap (§4). |

---

## 10. Phase 0 Action Checklist

1. **Lock the corpus from M1** (§1.1). Copy the 5 scheme URLs and every other M1 URL into `sources.yaml`, and set `m1_status`. Decide on extensions explicitly.
2. **Confirm the 5th scheme** and fill in all AMFI scheme codes (Direct/Regular × Growth/IDCW) from `NAVAll.txt`.
3. **Snapshot the `hdfcfund.com` documents** in a browser (scheme pages, KIM/SID/factsheet PDFs if in M1) into `data/snapshots/`.
4. **Find the correct AMFI and SEBI article URLs** (the v1 AMFI URL is a 404) and the specific Groww help articles from M1.
5. **Re-probe the `auto` sources from the deployment host** (403s can depend on IP), and record the results in §2.1.
6. **Check `robots.txt` and the terms** for each `auto` host, and the Google Play terms if collecting reviews.
7. **Load the corpus and fill in the coverage matrix** (§3.5). Turn ◐ into ✓ or ✗, and add ✗ cells to the uncovered seed questions.
8. **Prepare the reviews**: use the M2 CSV or collect for an explicit target week. Redact, keep original dates, and record collection metadata.
9. **Check the confusion overlap**: the dominant confusion in the seed reviews must match at least 2 allowlisted **stable** sources, so a canonical explainer with 2 links can be generated and reused.
10. **Write the 10 golden retrieval queries** on stable topics, with numbers copied verbatim from loaded chunks.
