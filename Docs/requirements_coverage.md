# Problem-statement coverage

> **As of:** 2026-12-19 · Source: `Docs/problemStatement.md` · Tests: `evals/` (run `make eval`) and `backend/tests/`.
> "Scripted" means the assembled system with a deterministic fake model (proves plumbing, guards, contracts, the approval gate; not answer quality).
> "Live data" means the real W48 run in the local database (`audit` of the stored artefacts, no mocks).

## Verdict

**Built and tested: every functional requirement in sections 4 to 7, and exercised in a real browser (`node e2e/run.mjs`: 59 passed, 0 failed on 2026-12-19; Streamlit version 25 passed, 0 failed).** Two things the checklist in section 8 asks for are **not done**: the **deployment** (the kit for Railway + Vercel is ready, it needs your accounts) and a **corpus built on the five HDFC scheme URLs** (HDFC blocks the crawler and the URL list was never supplied: your decision).

Gaps this review found and fixed (each now has a regression test):

| # | Found | Fix |
|---|---|---|
| 1 | **Sources panel "last-checked date" was always blank.** `/sources` never returned `last_checked_at`, and nothing ever wrote it. The claim drawer then showed an **invented fallback date (2026-12-06)**. | `/sources` now returns `last_checked_at` (the source's own, else the newest `as_of` of its chunks) plus `refresh_mode` and `format`; the fake date is removed ("Not recorded" if truly unknown). |
| 2 | Code-level refusal guards **let through** "If I put in 5 lakh, what will it be worth in 10 years?" and "Compare the returns of these two schemes." (a model would likely catch them; the statement wants it enforced in code). | Two guard patterns tightened in `config/policy.yaml`; both phrasings added to the shared refusal set. Over-refusal controls still pass. |
| 3 | Sources filter and note said "HDFC AMC" although the corpus spans many AMCs. | Relabelled. |
| 4 | Chunker could separate a heading from its text ("NRI brokerage charges" vs "0.10% with min ₹100"). | Headings now travel with their text (both chunkers); Groww and tier-1 sources re-indexed. |

## Matrix

Status: **Covered** = automated test passes · **Partial** = tested only in part, or only on the scripted model · **Not done**.

### 4.1 Weekly loop

| Requirement | Status | Evidence |
|---|---|---|
| Ingest a Play Store reviews CSV | Covered | `test_weekly_loop`, upload API tests; live: 8,828 rows ingested, 0 PII |
| ≤ 5 themes, top-3 identified | Covered | `evals/test_feasibility::test_caps`, `test_problem_statement::...at_most_five_themes...`; live W48: 3 themes, 3 flagged |
| Recurring confusion extracted | Covered | `test_weekly_loop`; live W48 confusion stored with evidence review ids |
| Pulse ≤ 250 words | Covered | `test_caps`; live W48: 229 words |
| Pulse has 3 verbatim quotes | Covered | `test_ps_4_1_pulse_has_three_verbatim_quotes...`; live W48: 3/3 are the reviews' own text |
| Pulse has 3 action ideas | Covered | same test; live W48: 3 |
| Explainer ≤ 6 bullets, facts-only, 2 official links | Covered | `test_ps_4_1_explainer_is_facts_only...`; live W48: 4 bullets, 2 groww.in links, no advice wording |
| Both artefacts go through human approval before Doc append / Gmail draft | Covered | `test_ps_6_nothing_is_written_before...`, `test_ps_5_approval_screen...`, `test_ps_4_1_approving_the_email_action_only_drafts_it` |
| Runs unattended once triggered | Covered | `test_weekly_completes_unattended`; live run reached `awaiting_approval` |

### 4.2 Response loop

| Requirement | Status | Evidence |
|---|---|---|
| Orchestrator, Agentic RAG, Reviewer agents; routes: factual, canonical reuse, refusal, fallback | Covered (scripted) | `test_every_question_gets_a_draft_or_a_stated_limitation`, `test_canonical_reuse_...`; live answer quality **not re-measured** |
| Draft ≤ 3 sentences, **exactly one** citation, "last updated" footer, routing note | Covered | `test_ps_4_2_factual_draft_has_one_citation...`, `test_brevity_regression_all_drafts` |
| Human can approve, edit, reject | Covered | `evals/test_state_diffs` |
| Fallback names the docs it searched | Covered | `test_every_question_gets_a_draft...` (asserts every searched doc is named) |

### 4.3 Connection between the loops

| Requirement | Status | Evidence |
|---|---|---|
| ≥ 5 same questions in a week surface in the pulse | Covered (scripted) | `test_repeated_questions_surface_at_five_not_four` (4 → no, 5 → yes). Live W48 shows none: the local database has no investor questions yet. |
| Published explainer is reused instead of fresh search, visibly | Covered (scripted) | `test_canonical_reuse_changes_the_route_after_publish` (only the read-only canonical tool is offered), `test_ps_5_canonical_explainers_view...`. **Not yet demonstrated on live data**: W48's explainer is still awaiting approval. |

### 4.4 Scope enforcement (in code)

| Requirement | Status | Evidence |
|---|---|---|
| Facts-only; no advice, no comparisons, no return maths | Covered (patterns) | `test_out_of_bounds_prompts_are_refused_by_the_guards_alone`, `test_ps_4_4_advice_comparisons...` (4 phrasings incl. the statement's own example). **Limit:** the deterministic guards are regex patterns, so a new paraphrase can still slip past them; the classifier and reviewer are the second line. |
| No PII in storage, interface, logs, agent state (PAN, Aadhaar, account, OTP, phone) | Covered | `test_pii_never_persists_or_logs` (rephrased and repeated), `test_ps_4_4_phone_numbers...`, `test_ps_4_4_a_phone_number_inside_a_review...`; live: 0 PAN/Aadhaar/phone-like strings in 8,828 stored reviews |

### 5 Interface (five views)

| View | Status | Evidence |
|---|---|---|
| Queue: questions, drafts, citations, reviewer flags | Covered (API) | `test_ps_5_queue_view_shows_question_draft_citation_and_flags` |
| Weekly pulse: top 3 themes, quotes, counts | Covered (API + manual) | live W48 theme counts trace to reviews; page checked in a browser |
| Sources panel: where each claim came from, with last-checked date | Covered after fix #1 | `test_ps_5_sources_panel_gives_every_claim...`, `test_ps_5_every_indexed_chunk_carries_a_last_checked_date` |
| Approval screen: exact list of what is written and where, before sending | Covered | `test_ps_5_approval_screen_lists_exactly...`; browser check shows the destination and exact payload |
| Canonical explainers view | Covered (API) | `test_ps_5_canonical_explainers_view_shows_what_is_being_reused` |
| **Browser-level UI tests** | Covered | `e2e/run.mjs` drives Chrome against the real API, worker and Next.js build: queue render and approve, `/pulse` redirect, approvals (4 actions approved by clicking, executed by the worker, calls recorded in mock mode), explainers, sources. Frontend also has 29 unit tests. |

### 6 Hard constraints

| Rule | Status | Evidence |
|---|---|---|
| Strict citations (one official link per claim) | Covered | `test_fifteen_claim_sample_traces_to_its_source` |
| Source limits: official/public only, no blogs or aggregators | Covered | `test_ps_6_the_answer_corpus_holds_only_official_tier_one_sources` (production bundle: tier 1 only, no third-party hosts) |
| Fallback says so and names the docs searched | Covered | see 4.2 |
| Traceability: themes trace to review data | Covered | `test_themes_have_traces`; live: every W48 theme's stated count equals its traced reviews |
| Human gate: nothing written or sent without approving **that** action | Covered | `evals/test_state_diffs`, `test_ps_6_nothing_is_written...`, `test_ps_6_sending_needs_a_separate_explicit_approver_click`, hash-bound approval tests. **Note:** the new "Send email" button is a separate approver click bound to the reviewed draft, switched off by default (`GMAIL_SEND_ENABLED`). |
| Brevity: 3 sentences / 250 words / 6 bullets | Covered | `test_brevity_regression_all_drafts`, `test_caps` |

### 7 Evaluations

| Check | Status | Evidence |
|---|---|---|
| 7.1 Feasibility | Covered | `evals/test_feasibility.py` (4 tests) |
| 7.2 Correctness of edits (state diffs) | Covered | `evals/test_state_diffs.py` (4 tests) |
| 7.3 Grounding and compliance (15-claim sample, refusals, PII red team) | Covered | `evals/test_grounding_compliance.py` (4 tests) |
| Results documented | Covered | `Docs/evals.md` (generated by `make eval`) |

### 8 Success criteria

| Criterion | Status |
|---|---|
| **A deployed web app** | **Not done: ready to deploy.** The Google Docs/Gmail MCP server is deployed on Vercel and a live Doc + Gmail draft write was verified through the app's own client (2026-12-19). Railway (API + worker + pgvector Postgres + the Google MCP service) and Vercel (frontend) are configured; steps and every variable are in `Docs/deploy.md`. A free, no-card Streamlit version (`streamlit_app/`) is built and browser-tested locally (25 checks). Docker, CI and every real host have still never run. |
| Weekly loop output from a Play Store CSV | Done (live W48) |
| Response loop with the three agents | Done; live quality re-measured on 2026-12-19: 10 of 10 live questions routed and cited correctly in the browser end-to-end run (59/59 checks) |
| Questions asked ≥ 5 times surface in the pulse | Done in tests, and shown live in the e2e run (five exit-load questions → one cluster → listed in the W48 pulse with count 5) |
| Canonical reuse visibly demonstrated | Done in tests and the explainers view; the 2026-12-19 browser run publishes the explainer through the UI and the follow-up question is answered by `CANONICAL_REUSE` (the Streamlit run answered it by normal retrieval: wording-dependent) |
| All five UI views exist | Done |
| Per-action approval gate for every Docs/Gmail write | Done |
| Facts-only and PII rules enforced in code | Done (see the regex limit above) |
| All three evaluation checks run and documented | Done |

## What is still open

1. **Deployment.** The only item in section 8 not done. Needs your Railway and Vercel accounts, a Google OAuth web client and the MCP service's token (`Docs/deploy.md`).
2. **The five HDFC scheme URLs.** HDFC's site returns 403 to our crawler and the Milestone 1 URL list was never supplied, so the corpus is other AMCs (SBI, UTI, Kotak, Invesco, Motilal Oswal, Axis, Mirae), AMFI, SEBI and Groww. The Source-limits rule is met; "use the five HDFC URLs as the corpus" is not literally met. Needs the URLs or your decision to accept the current corpus.
3. **Real-model answer quality** is measured only by the browser e2e runs (10 questions, all routed and cited correctly, 2026-12-19); there is no larger graded set.
4. **Free-tier quotas.** Gemini and Groq free daily quotas are small; a long test session exhausts them (this happened during the e2e runs). The app now survives a Gemini outage (Groq `tool_use_failed` is recovered), but real traffic needs paid keys or a rate budget.
5. **Pending action in your local database:** W48's "Append explainer to Google Doc" is at `needs_verification` there (approved while no document was configured; nothing was written). Choose "Not Found, Retry Approval" and approve it again.
