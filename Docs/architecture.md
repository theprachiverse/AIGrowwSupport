# Architecture: Groww Multi-Agent Support & Product Feedback System

> **Status:** Draft v2 · **Date:** 2026-12-06
> **Source requirements:** [`problemStatement.md`](./problemStatement.md) (same content as `problemStatement.txt`)
> **Implementation plan:** [`implementation.md`](./implementation.md)
> **Scope:** Milestone 3: multi-agent system + Agentic RAG, scheduled execution, web UI, evaluations, deployment.
>
> **v2 changes:** this version includes refinements R1–R12 from `implementation.md` §1: canonical search as a code pre-step, a view for repeated-question counts, reviews tied to uploads, a narrower comparison guard, fastembed, code-selected quotes, the k range for clustering, a link in fallback drafts, Google ID-token auth, the ISO-week window, executor crash recovery, and rejection of human edits containing PII.
>
> **v2.1 changes:** refinements R13–R17 from the data-sourcing research ([`research.md`](./research.md)): content-hashed chunk IDs, volatile vs stable facts with as-of dates, manual refresh for `hdfcfund.com` (403 to automated clients), explicit target weeks instead of date-shifting, and short reviews kept out of clustering. Scheme names now follow AMFI (e.g. **HDFC Mid Cap Fund**).

---

## Table of Contents

1. [Goals and Design Principles](#1-goals-and-design-principles)
2. [System Context](#2-system-context)
3. [High-Level Architecture](#3-high-level-architecture)
4. [Technology Stack](#4-technology-stack)
5. [Trust Boundaries and the Privacy Firewall](#5-trust-boundaries-and-the-privacy-firewall)
6. [The Weekly Loop](#6-the-weekly-loop)
7. [The Response Loop](#7-the-response-loop)
8. [The Connection Between the Loops](#8-the-connection-between-the-loops)
9. [Agentic RAG Design](#9-agentic-rag-design)
10. [Scope Enforcement in Code](#10-scope-enforcement-in-code)
11. [Human Approval Gate and MCP Execution](#11-human-approval-gate-and-mcp-execution)
12. [Data Model](#12-data-model)
13. [Backend API](#13-backend-api)
14. [User Interface](#14-user-interface)
15. [Scheduling and Job Execution](#15-scheduling-and-job-execution)
16. [LLM Usage (Claude API)](#16-llm-usage-claude-api)
17. [Observability and Logging](#17-observability-and-logging)
18. [Evaluation Architecture](#18-evaluation-architecture)
19. [Deployment](#19-deployment)
20. [Repository Layout](#20-repository-layout)
21. [Requirements Traceability Matrix](#21-requirements-traceability-matrix)
22. [Assumptions, Risks and Open Decisions](#22-assumptions-risks-and-open-decisions)

---

## 1. Goals and Design Principles

### 1.1 Goals

| # | Goal | Source |
|---|------|--------|
| G1 | Turn Play Store reviews into ≤5 themes, a top-3 selection, a ≤250-word pulse and a ≤6-bullet canonical explainer, every week, on a schedule. | §4.1 |
| G2 | Turn investor questions into ≤3-sentence, single-citation, compliance-checked reply drafts. | §4.2 |
| G3 | Connect the loops: questions repeated ≥5 times a week go into the pulse, and approved explainers become canonical RAG sources. | §4.3 |
| G4 | Nothing goes to Google Docs or Gmail without a per-action human approval. | §6 Human Gate |
| G5 | Facts-only and no-PII rules are enforced in **code**, not only in prompts. | §4.4 |
| G6 | Ship a deployed web app with 5 views and a reproducible evaluation suite. | §5, §7 |

### 1.2 Design Principles

1. **Deterministic shell, probabilistic core.** Every hard rule (PII, brevity, citation count, source allowlist, approval) is a code check that runs *around* the LLM calls. The LLM proposes, the code decides.
2. **Redact at the edge.** Raw user text is redacted in the request handler or CSV reader, before it touches the database, logs, queues, agent state or the LLM. Nothing downstream of the edge can hold PII.
3. **Least privilege for agents.** No agent has a tool that writes to Google Docs or Gmail. Only the **Action Executor** can call those MCP tools, and only for an action a human has approved.
4. **Every artifact is traceable.** Each theme links to review IDs, each claim links to a source chunk, and each draft records a routing trace. The UI renders these links; it does not reconstruct them.
5. **Idempotent, resumable jobs.** Weekly runs are keyed by ISO week. Re-running a failed step never duplicates artifacts or actions.
6. **Reuse prior milestones.** The Milestone 1 corpus, refusal logic and RAG tool, and the Milestone 2 clustering, pulse generation and MCP workflow, are wrapped as modules, not rewritten.

---

## 2. System Context

```mermaid
flowchart LR
    subgraph People
        SA[Support Agent]
        GT[Growth / Product Team]
        AP[Approver]
    end

    subgraph External Sources
        PS[(Play Store reviews CSV)]
        OS[Official sources<br/>HDFC AMC scheme pages · AMFI · SEBI · Groww]
    end

    subgraph System[Groww Support & Feedback System]
        APP[Web App + Backend + Workers]
    end

    subgraph External Services
        CL[Claude API]
        GD[Google Docs MCP server]
        GM[Gmail MCP server]
    end

    PS -->|weekly upload / fetch| APP
    OS -->|corpus refresh| APP
    SA -->|questions, edits, approve/reject| APP
    AP -->|approve MCP actions| APP
    APP -->|redacted prompts only| CL
    APP -->|approved actions only| GD
    APP -->|approved drafts only| GM
    GD --> GT
    GM --> GT
```

| Actor / system | Interaction |
|---|---|
| **Support agent** | Submits or imports investor questions, then reviews, edits, approves or rejects drafts in the Queue view. |
| **Approver** (may be the same person) | Approves each MCP action on the Approval screen. |
| **Growth team** | Receives the pulse via Google Doc and a Gmail draft. |
| **Claude API** | Runs the agents' reasoning: routing, retrieval planning, drafting, review, theme labelling and pulse writing. It only ever receives redacted text. |
| **Google Docs / Gmail MCP servers** | Carried over from Milestone 2. They are called only by the Action Executor. |

---

## 3. High-Level Architecture

```mermaid
flowchart TB
    subgraph Frontend[Next.js Web App]
        QV[Queue view]
        PV[Weekly pulse view]
        SP[Sources panel]
        AS[Approval screen]
        CE[Canonical explainers view]
    end

    subgraph Backend[FastAPI Backend]
        API[REST API]
        PF[Privacy Firewall<br/>redactor + validators]
        GATE[Approval Service]
    end

    subgraph Workers[Worker Processes]
        SCH[Scheduler]
        WL[Weekly Loop pipeline]
        RL[Response Loop pipeline]
        AX[Action Executor<br/>MCP client]
        CR[Corpus Refresher]
    end

    subgraph Agents[Agent Layer]
        ORC[Orchestrator agent]
        RAG[Agentic RAG agent]
        REV[Reviewer agent]
        TH[Theme / Pulse / Explainer agents]
    end

    subgraph Data[PostgreSQL + pgvector]
        DB[(Relational tables)]
        VS[(Vector index)]
        JQ[(Job queue)]
    end

    Frontend <--> API
    API --> PF --> DB
    API --> GATE --> JQ
    SCH --> JQ
    JQ --> WL & RL & AX & CR
    WL --> TH
    RL --> ORC --> RAG --> REV
    RAG <--> VS
    TH <--> VS
    WL & RL --> DB
    AX -->|approved only| MCP[(Google Docs / Gmail MCP)]
    Agents -->|redacted| CLAUDE[(Claude API)]
```

### 3.1 Component Responsibilities

| Component | Responsibility |
|---|---|
| **Web App (Next.js)** | The five views, plus login. Holds no business logic and reads everything through the API. |
| **REST API (FastAPI)** | CRUD for questions, drafts, runs, actions and sources. It is the only entry point for user input. |
| **Privacy Firewall** | Redacts PII from every inbound payload and CSV row. It also provides the `RedactedText` type that the downstream code requires (see §5). |
| **Approval Service** | Creates, approves and rejects `PendingAction`s, binding each approval to a content hash. |
| **Scheduler** | Enqueues the weekly loop, corpus refresh, action expiry and stale-action recovery on cron. |
| **Weekly Loop pipeline** | Ingest → cluster → top-3 → confusion → pulse + explainer → validate → create pending actions. |
| **Response Loop pipeline** | For each queued question: Orchestrator → (Agentic RAG) → Reviewer → draft in the queue. |
| **Action Executor** | The only holder of MCP write credentials. It executes one approved action per job. |
| **Corpus Refresher** | Daily, for `refresh_mode: auto` sources: re-fetches, diffs at chunk level, re-embeds changed chunks, updates `last_checked_at`, and retires explainers whose cited stable chunks changed. `manual` sources (`hdfcfund.com`) are reloaded from browser snapshots (§9.1). |
| **PostgreSQL + pgvector** | System of record, vector index and job queue (`SELECT … FOR UPDATE SKIP LOCKED`), all in one store. |

---

## 4. Technology Stack

| Layer | Choice | Rationale |
|---|---|---|
| Backend language | **Python 3.12** | Matches typical M1/M2 RAG and clustering code (pandas, scikit-learn, embeddings). |
| API framework | **FastAPI** + Pydantic v2 | Typed request models make the redaction boundary enforceable. |
| LLM | **Claude Opus 5.5** (`claude-opus-5-5`) via the official `anthropic` Python SDK | Default model; effort is tuned per agent (§16). |
| Agent orchestration | **Code-controlled workflow** with explicit state machines, and a manual tool-use loop for the RAG agent | The per-action human gate, custom PII-safe logging and conditional routing need full control of the loop. A hosted agent runtime would also keep session history outside our redaction guarantees. |
| Embeddings | **`fastembed`** running `BAAI/bge-small-en-v1.5` (384-dim) on ONNX | Free and deterministic, and no text leaves the backend for embedding. No PyTorch dependency, so the worker image is ~10× smaller and fits free-tier memory. |
| Vector store | **pgvector** in the same Postgres instance | One store, transactional consistency with relational data. |
| Clustering | scikit-learn (KMeans with k ≤ 5, chosen by silhouette score), reusing the M2 module | Hard cap of 5 themes, enforced in code. |
| Job queue / scheduler | Postgres-backed queue + **APScheduler**, with leadership through a Postgres advisory lock | No extra infrastructure. |
| MCP client | Official `mcp` Python SDK, connecting to the M2 Google Docs and Gmail MCP servers | Reuses the M2 integration. |
| Frontend | **Next.js** (App Router) + TypeScript + Tailwind | Five views; deploys easily. |
| Auth | Google sign-in via NextAuth. The frontend forwards the **Google ID token**; the backend verifies it with `google-auth` and maps the email to a role (`support` or `approver`) from an allowlist. | Approvals must be attributable to a named approver, without shared-secret JWT plumbing between Next.js and FastAPI. |
| Evals | `pytest` + custom harness writing to `eval_runs` and `Docs/evals.md` | Repeatable over the assembled system. |
| Hosting | Vercel (frontend), Render / Railway / Fly.io (API + worker), Neon / Supabase (Postgres) | Free or low-cost tiers suit a graduation project. |

> If Milestone 1 or 2 used a different stack, keep it and map the components in this document onto it. The architecture does not depend on these specific products.

---

## 5. Trust Boundaries and the Privacy Firewall

### 5.1 Boundaries

```mermaid
flowchart LR
    subgraph Untrusted[Untrusted zone: raw input]
        U1[Question form / import]
        U2[Reviews CSV]
        U3[Draft edits]
    end
    subgraph Edge[Privacy Firewall]
        N[Normalize] --> D[Detect] --> R[Redact / Refuse]
    end
    subgraph Trusted[Trusted zone: RedactedText only]
        DB[(DB)]
        LOG[(Logs)]
        ST[(Agent state)]
        LLM[(Claude API)]
    end
    U1 & U2 & U3 --> N
    R --> DB & LOG & ST & LLM
```

Raw text exists only in memory inside the request handler or CSV row reader. It is never persisted, logged, queued or sent anywhere.

### 5.2 Detection

| PII type | Detector (after normalization) | Notes |
|---|---|---|
| **PAN** | `[A-Z]{5}[0-9]{4}[A-Z]` | Case-insensitive. Matched on the de-spaced, de-punctuated form so "abcde 1234 f" is caught. |
| **Aadhaar** | 12 digits starting 2–9, **Verhoeff checksum** valid; also any 12-digit run near the words aadhaar/aadhar/uid | Handles `XXXX XXXX XXXX` and `XXXX-XXXX-XXXX`. |
| **Account number** | 9–18 digit run, or any digit run near account/a/c/acct/folio/IFSC | Bias toward over-redaction. |
| **OTP** | 4–8 digit run within N tokens of otp/code/pin/verification | Any standalone 4–8 digit run in a question is also redacted unless it is clearly a year (19xx/20xx) or an amount with ₹ or Rs. |
| **Phone** | `(\+?91[\s-]?)?[6-9]\d{9}` on the de-spaced form | Also catches `+91 98765 43210`. |
| **Email** (defence in depth) | Standard email regex | Not in the spec, but redacted as well. |
| **UPI ID / card number** (defence in depth) | `\S+@[a-z]+` UPI handles; 13–19 digit runs passing Luhn | Optional. |

**The normalizer runs first** so that rephrased and obfuscated PII is still caught:

- Unicode NFKC normalization, so full-width and other look-alike digits become ASCII.
- Number words become digits ("nine eight seven…" → "987…"), covering English and common Hinglish ("ek do teen").
- Separators between digits and letters (spaces, dots, dashes, slashes) are collapsed for detection only, and span offsets are mapped back to the original text.
- Zero-width characters are removed.

### 5.3 Actions on Detection

| Context | Action |
|---|---|
| Investor question | Replace each match with a typed token such as `[REDACTED_PAN]`. If what remains is still an answerable factual MF question, continue and set `pii_redacted=true` (shown as a flag). If the question is about the person's own account (it depends on the redacted value), return a templated refusal that points to official Groww support channels. |
| Review CSV row | Redact in place. Rows that are mostly PII are dropped and counted in `ingest_stats.dropped_pii_rows`. Redacted rows are excluded from **quote candidates**, so pulse quotes contain no tokens. |
| Draft edit by a human | Checked with `assert_clean()`, which verifies and never rewrites. If the edit contains PII, it is rejected with a 422 error before persistence, so the approver sees exactly what they wrote or an error. |
| LLM output | Scanned by the same detectors (the model could echo or hallucinate digits). A match blocks the output and triggers a retry. |

### 5.4 Enforcing It in Code

```python
# privacy/types.py
class RedactedText(str):
    """Text that has passed the Privacy Firewall. Constructible only via redact()."""
    __slots__ = ()
    def __new__(cls, *_args, **_kw):
        raise TypeError("Use privacy.redact() to create RedactedText")

def redact(raw: str) -> RedactionResult:  # transforms: returns RedactedText + findings (types/counts only, never values)
    ...

def assert_clean(text: str) -> RedactedText:  # verifies: for model outputs and human edits; raises PIILeakError
    ...
```

Any `str` operation on a `RedactedText` (slicing, `+`, formatting) returns a plain `str`, so derived text must go through the firewall again before it can be stored.

- Every DB model field that holds free text, every agent-state field and every LLM prompt builder is typed `RedactedText`. A static check (mypy plus a custom lint rule) fails the build if a raw `str` from a request reaches them.
- User- and LLM-derived text columns use a SQLAlchemy `RedactedTextType` (JSON columns use `CleanJSONType`). It rejects a plain `str` and re-runs the detectors on every write, raising if anything matches. This is the second line of defence. Corpus text (`chunks.text`) is official content and uses plain `Text`.
- The `anthropic` client is wrapped by `llm.call()`, which re-scans the full serialized request and refuses to send it if a detector fires. This is the third line of defence.
- Findings are logged as **counts and types only** (`{"PAN": 1}`), never values, offsets or hashes of values. A hash of a 10-character PAN can be brute-forced, so it would count as PII.

---

## 6. The Weekly Loop

### 6.1 Pipeline

```mermaid
flowchart TB
    A[1. Ingest CSV<br/>validate · redact · dedupe · select previous ISO week] --> B[2. Embed reviews]
    B --> C[3. Cluster, k ≤ 5<br/>KMeans, silhouette-selected in k = 3…5]
    C --> D[4. Label themes<br/>LLM names each cluster from sampled reviews]
    D --> E[5. Rank, top 3 by review count]
    E --> F[6. Extract recurring confusion<br/>LLM, evidence = review IDs]
    F --> G[7. Pull repeated questions<br/>≥5 this week, from Response Loop]
    G --> H[8. Write Pulse<br/>≤250 words · 3 verbatim quotes · 3 actions]
    F --> I[9. Write Canonical Explainer<br/>Agentic RAG · ≤6 bullets · 2 official links]
    H & I --> J[10. Validate<br/>caps · verbatim · links · PII]
    J -->|fail| K[Regenerate with validator feedback, max 3]
    K --> J
    J -->|pass| L[11. Create PendingActions<br/>status = awaiting_approval]
    L --> M((Human gate))
```

### 6.2 Step Details

| Step | Implementation | Output / guarantee |
|---|---|---|
| **1. Ingest** | Uploads and the configured `REVIEWS_CSV_PATH` are imported into `reviews` as they arrive. Each import checks the schema (`review_id, date, rating, text, app_version?`), redacts row by row, drops rows that are mostly PII, and dedupes by `external_review_id`. The run then selects reviews dated in its target ISO week (Monday 00:00 to Sunday 23:59 IST): the **previous week** for scheduled runs, or **any week** given to a manual run. Review dates are always the original Play Store dates and are never shifted, which keeps themes traceable to real data. Reviews with fewer than 4 words are stored and counted but left out of clustering. Reviews belong to an **upload**, not a run: a CSV can span weeks, and re-running a week never re-ingests. | `review_uploads` + `reviews` rows; ingest stats. The raw file is read from the upload stream and never written to disk or DB. |
| **2. Embed** | Local embedding model, batched; only reviews missing an embedding. | `reviews.embedding` |
| **3. Cluster** | Picks k by best silhouette score: k = 3…5 when n ≥ 30, k = 2…5 when 20 ≤ n < 30, and k = 1 when n < 20. Starting at 3 for normal volumes guarantees a top 3, since silhouette often prefers k = 2. **k is capped at 5 in code.** | `themes` (≤5) and `theme_reviews` membership |
| **4. Label** | One structured-output LLM call per cluster, with the 20 reviews closest to the centroid. Returns `{label, description}` and picks from a canonical label set where possible (onboarding, KYC, payments, statements, withdrawals, other). | Human-readable theme names |
| **5. Rank** | Sorted by `review_count`, with ties broken by average negative rating. Done in code, not by the LLM. | `themes.rank` with the top 3 marked |
| **6. Confusion** | An LLM receives the top-3 themes' reviews and returns `{confusion_statement, theme_id, evidence_review_ids[≥3]}`. The code verifies that each evidence ID exists in that theme. | `confusions` row |
| **7. Repeated questions** | Reads the `question_weekly_counts` **view** where `n ≥ 5` for the run's ISO week (§8.1). | Input to the pulse; stored in `pulse_repeated_questions` |
| **8. Pulse** | The code builds quote **candidates**: reviews in the top-3 themes with no PII and no redaction tokens, 8–40 words, closest to their theme's centroid, 6 per theme. An LLM writer gets the theme stats, the candidates (with IDs), the confusion and the repeated questions. It returns `{theme_lines[3], confusion_line, quote_review_ids[3], actions[3]}`, **IDs only for quotes**. The code renders the fixed template (§6.3) and inserts `reviews.text` verbatim, so quotes are verbatim by construction. | `pulses` + `pulse_quotes` + `pulse_repeated_questions` rows |
| **9. Explainer** | Runs the **Agentic RAG agent** (§9) in *explainer mode*, with the confusion statement as the goal. It returns `{title, bullets[≤6]{text, source_id}, links[2]}`. | `explainers` row (status `pending_approval`) |
| **10. Validate** | Deterministic validators (§10.3). On failure the validator messages go back to the writer (max 3 attempts). After that, the run is marked `needs_attention` and the reason is shown in the UI; nothing is sent. | Pass or fail with reasons |
| **11. Pending actions** | Creates **separate** actions (§11): `GDOC_APPEND_PULSE`, `GDOC_APPEND_EXPLAINER`, `GMAIL_DRAFT_PULSE`, and the internal `PUBLISH_CANONICAL_EXPLAINER`. | One row per action, each with an exact payload preview |

### 6.3 Pulse Template (Fixed Structure)

```
Groww Weekly Product Pulse: Week {ISO week}, {date range}
Reviews analysed: {n} ({s} too short to theme) · Themes: {k}

Top themes
1. {Theme A} ({count} reviews): {one line}
2. {Theme B} ({count} reviews): {one line}
3. {Theme C} ({count} reviews): {one line}

Recurring confusion: {confusion_statement}

What users said
• "{verbatim quote 1}"
• "{verbatim quote 2}"
• "{verbatim quote 3}"

Repeated support questions (≥5 this week)
• "{canonical question}" ({count}×)

Action ideas
1. … 2. … 3. …
```

The **≤250-word** count is measured by the validator over the whole rendered body. If more than 3 questions qualify as repeated, the text includes the top 3 by count; the pulse view lists all of them.

### 6.4 Run Lifecycle

`scheduled → ingesting → clustering → generating → validating → awaiting_approval → completed`, with `failed` (retryable) and `needs_attention` (validator exhausted) as side exits. Each step persists its output before the next one starts, so a retry resumes from the last completed step. Each step is idempotent: it replaces the rows it owns for the run inside one transaction. The run is keyed by `(iso_year, iso_week)` with a unique constraint. Re-triggering the same week either resumes it or, with `force=true`, creates a new **revision**.

---

## 7. The Response Loop

### 7.1 Flow per Question

```mermaid
sequenceDiagram
    autonumber
    participant UI as Queue view / Import
    participant API as API + Privacy Firewall
    participant Q as Job queue
    participant O as Orchestrator
    participant G as Pre-guards (code)
    participant R as Agentic RAG agent
    participant V as Reviewer agent + validators
    participant DB as DB

    UI->>API: POST /questions {text}
    API->>API: redact(text) → RedactedText
    API->>DB: insert question (status=queued)
    API->>Q: enqueue respond(question_id)
    Q->>O: run
    O->>G: deterministic scope guards
    alt advice / comparison / returns / account-specific
        G-->>O: route = REFUSE (reason)
    else in scope
        O->>O: LLM intent + scheme classification (structured output)
        O->>R: route = FACTUAL
        R->>R: canonical search in code → fix route (CANONICAL_REUSE or FACTUAL_LOOKUP) and tool set
        R->>R: plan → search corpus → read chunks (FACTUAL_LOOKUP only)
        R-->>O: answer + claims[source_chunk_id] OR not_covered + docs_searched
    end
    O->>V: candidate draft (or refusal / fallback template)
    V->>V: deterministic validators + LLM compliance review
    V-->>DB: draft (status=ready | flagged) + routing note + flags
    UI->>API: approve / edit / reject (per draft)
```

### 7.2 Routes

The Orchestrator always ends in exactly one route, so feasibility check §7.1 is guaranteed by construction.

| Route | Triggered when | Produced by | Draft shape |
|---|---|---|---|
| `REFUSE_ADVICE` | Pre-guard or classifier detects advice, recommendation, comparison, return calculation, prediction or suitability | Template | Polite facts-only refusal + **one educational link** (e.g. AMFI investor education or SEBI investor page) |
| `REFUSE_ACCOUNT` | The question needs the user's own account data, or PII was the substance of the question | Template | Refusal + official Groww help link |
| `CANONICAL_REUSE` | A published canonical explainer matches above the similarity threshold (§8.2) | RAG agent (no fresh corpus search) | ≤3 sentences from the explainer, its source link, footer |
| `FACTUAL_LOOKUP` | In-scope MF / exit-load / KYC factual question | RAG agent | ≤3 sentences, 1 citation, footer |
| `FALLBACK_NOT_COVERED` | The RAG agent finds insufficient evidence | Template + RAG trace | "I couldn't find this in the official documents I searched: {doc list}." + **one link** (the primary document attempted) + footer |

Every route renders a body, **exactly one** citation link and a footer. Templates take their link from the educational or help sources in the allowlist, and fallbacks from the primary document attempted, so one validator covers all routes.
| `OUT_OF_DOMAIN` | Not about MFs, KYC or Groww product facts | Template | Polite scope message + educational link |

### 7.3 Orchestrator

1. **Deterministic pre-guards** (`scope/guards.py`, patterns in `config/policy.yaml`) use regex and keyword lists with Hinglish variants, for example: *should I*, *which is better*, *best fund*, *recommend*, *worth investing*, *outperform*, *returns will*, *how much will I get*, *calculate*, *if I invest ₹X*, *guaranteed*, *my account / my folio*. A guard hit routes straight to a refusal. The LLM cannot override a guard hit. Plain *vs* and *compare* are **not** guards, because "direct vs regular plan expense ratio" is a factual fee question; the classifier decides those.
2. **LLM classifier** (structured output, effort `low`) returns `{intent: factual|advice|comparison|returns|account_specific|out_of_domain, topic: expense_ratio|exit_load|nav|riskometer|benchmark|min_sip|lock_in|kyc|other, scheme: <one of 5 HDFC schemes>|null, confidence}`. This catches advice the regex missed. The final route is the **more restrictive** of the guard result and the classifier result.
3. Writes the **routing note**, for example: `Route: FACTUAL_LOOKUP · Agent: Agentic RAG · Why: factual exit-load question about HDFC Mid-Cap; no canonical explainer matched (best 0.62 < 0.80)`.

### 7.4 Reviewer Agent

The reviewer runs in two layers. A draft can only become `ready` if both pass.

| Layer | Checks |
|---|---|
| **Deterministic validators** (§10.3) | Sentence count ≤3 · exactly one URL · URL is in the source allowlist · URL equals the cited chunk's source URL · footer present and well-formed · no PII · no banned advice phrases · no percentages or ₹ figures that are absent from the cited chunk (blocks invented numbers and return calculations). |
| **LLM compliance review** (structured output, effort `high`) | Returns `{compliant, flags[{code, message}]}` covering implicit advice, suitability language, comparative framing, forward-looking statements, tone, and whether the answer is supported by the provided chunk text. |

Outcomes:

- **Pass** → `status=ready`.
- **Fixable fail** (e.g. 4 sentences) → one automatic regeneration with feedback.
- **Policy fail** → `status=flagged` with a visible flag such as *"Flagged: User asked for advice"* or *"Flagged: Unsupported numeric claim"*, and the draft is replaced by the safe template for that route.

### 7.5 Draft Format

```
{≤3 sentences of facts}
Source: {single official URL}
Last updated: {chunk.as_of if present, else source.last_checked_at, as DD MMM YYYY} · Facts only, not investment advice.
```

For volatile facts (NAV, TER, AUM) the footer shows the date printed in the source (e.g. the NAV date), not the date it was fetched. PDF citations point to the page: `url#page=N`.

Internal fields that are not shown to investors: `routing_note`, `claims[]` (claim text → `source_chunk_id`), `reviewer_flags[]` and `model_trace_id`.

### 7.6 Human Decision

Each draft is independent. In each case the write touches only that `draft_id`'s rows, inside one transaction (verified in eval §18.2).

- **Approve:** status changes to `approved`, recording approver and timestamp. Nothing is sent externally; approved replies are exported or copied by support.
- **Edit:** creates a new `draft_versions` row. The edited text goes through the Privacy Firewall and the deterministic validators; a validator failure is shown as a warning, and PII is a hard block.
- **Reject:** status changes to `rejected`, with an optional reason.

---

## 8. The Connection Between the Loops

### 8.1 Response Loop → Weekly Loop: Repeated Questions

```mermaid
flowchart LR
    Q[New redacted question] --> E[Embed]
    E --> M{Nearest question cluster<br/>cosine ≥ 0.85 and same scheme/topic?}
    M -->|yes| A[Assign to cluster]
    M -->|no| N[Create cluster<br/>LLM writes canonical form]
    A & N --> C[question_weekly_counts view<br/>COUNT per cluster_id × ISO week]
    C --> T{n ≥ 5?}
    T -->|yes| S[Included in pulse §6.2 step 7<br/>recorded in pulse_repeated_questions]
```

- **Sameness** means the same **cluster**, so "What's the expense ratio of HDFC Mid Cap?" and "hdfc midcap TER kitna hai" count together. Clustering uses the embedding plus a match on the structured `(topic, scheme)` from the Orchestrator, which stops "exit load of Mid-Cap" from merging with "exit load of Small-Cap".
- Only questions the classifier marks `intent = factual` are clustered: the spec counts "the same mutual fund question", not refused requests.
- Counts are per **ISO week in IST** and count distinct question rows. They come from a **SQL view** over `questions`, so they can never drift from the source rows and no rollup job is needed. The weekly loop uses the same ISO-week boundary for reviews, so "5 times in a week" means the same thing in both loops.
- The pulse view also shows these questions with their counts. The pulse text includes them under a dedicated heading, which counts toward the 250 words.
- **Demonstration:** seed data includes one question phrased 6 ways, so the link is visible in the demo.

### 8.2 Weekly Loop → Response Loop: Canonical Explainers

```mermaid
stateDiagram-v2
    [*] --> draft: Weekly Loop generates
    draft --> pending_approval: validators pass
    pending_approval --> published: Approver approves PUBLISH_CANONICAL_EXPLAINER
    pending_approval --> rejected
    published --> superseded: newer explainer for same confusion published
    published --> retired: manual retire / source changed
```

- Only `published` explainers are visible to the RAG agent. An explainer is an internal knowledge artifact, so it still needs human approval before it becomes canonical.
- On publish, each bullet is embedded and stored as a `canonical_chunks` row with `explainer_id`, `bullet_idx` and `source_id`. Every bullet keeps its own official source link, so citations still resolve to the Milestone 1 corpus.
- Canonical search is **always run first, in code**, before the RAG agent's loop starts. If the top hit is ≥ 0.80, the route is fixed as `CANONICAL_REUSE`: the agent gets only the matched explainer's bullets (and their chunk IDs) and **no corpus tools**, so it cannot search fresh. Otherwise the route is `FACTUAL_LOOKUP` with the corpus tools. Fixing the route and tool set at the start is a guarantee by construction. It also keeps the tool list stable across the conversation, which prompt caching needs. The reviewer still checks that the reused explainer answers the question. The routing note records `CANONICAL_REUSE · explainer CE-2026-W49-01 · similarity 0.91`.
- A newly published explainer **supersedes** any published explainer for the same confusion theme.
- Each reuse writes `explainer_usages(explainer_id, question_id, at)`, and the Canonical Explainers view shows a live reuse count.
- **Explainers cite stable facts only.** Bullets may not cite volatile chunks (NAV, TER, AUM), because those change too often for a canonical answer.
- **Retirement:** if a refresh deactivates a stable chunk that an explainer's bullet cites (its text changed), the explainer is set to `retired`, and reuse stops until a new one is approved. Changes elsewhere in the same document, and cosmetic changes removed by the boilerplate filter, do not retire anything.
- **Demonstration:** a demo script runs a question before and after publication. The first produces `FACTUAL_LOOKUP` with N corpus tool calls; the second produces `CANONICAL_REUSE` with 0 corpus calls. Both traces are shown side by side.

---

## 9. Agentic RAG Design

### 9.1 Corpus

| Source | Content | Refresh | Notes |
|---|---|---|---|
| **5 HDFC scheme URLs** (Milestone 1) | Scheme pages, plus KIM / SID / factsheet for the same 5 schemes if in M1: expense ratio, exit load, benchmark, riskometer, minimums, lock-in, fund manager, AUM | **Manual** (browser snapshots; `hdfcfund.com` returns 403 to automated clients) | Mandatory, primary corpus. |
| AMFI `NAVAll.txt` | Daily NAV per scheme, plan and option | Auto, daily | Filtered by AMFI scheme code; **volatile**. |
| AMFI pages | Investor education, KYC process, NAV and cut-off rules | Auto | Definitions and educational links. Specific articles only. |
| SEBI pages | Rules on exit loads, KYC, riskometer, categorization | Auto | Regulation facts and educational links. Specific articles only. |
| Groww help articles (as provided in M1) | KYC status, redemption, autopay, statements | Auto | Specific articles only, never `/help` itself. |
| **Canonical explainers** (dynamic) | Approved explainer bullets | – | Each bullet carries an underlying official URL, from a stable source only. |

Every source other than the 5 scheme URLs must be in the Milestone 1 corpus (`m1_status: confirmed`), or be documented as a deliberate extension; `to_confirm` sources are not loaded. Source-by-source details, live probe results and the topic × scheme coverage matrix are in [`research.md`](./research.md).

**Scheme names** follow AMFI's `NAVAll.txt` (e.g. **HDFC Mid Cap Fund**, formerly "HDFC Mid-Cap Opportunities Fund"). Old names are kept as aliases in `sources.yaml`.

**Allowlist:** `config/sources.yaml` lists every permitted document, marked `kind: corpus` or `kind: educational`, with `format`, `refresh_mode`, `volatility` and `m1_status`, plus the permitted domains (e.g. `hdfcfund.com`, `amfiindia.com`, `sebi.gov.in`, `groww.in`). The fetcher, the citation validator and the UI all read from this single file. `is_allowed(url)` requires an **exact URL match** to a listed source, after stripping an optional `#page=N` suffix for PDFs. Domains are only a sanity check when you add entries. A URL outside the allowlist cannot be stored as a source, and therefore cannot be cited.

**Chunking:** split by page section and table row. Tables (fees, exit-load slabs) are kept as whole rows so numbers stay with their labels. Multi-scheme PDFs (KIMs, factsheets) are tagged per section with the scheme they describe; sections for other schemes are dropped. Each chunk keeps `source_id`, `section`, `page`, `scheme`, `content_hash`, `volatile` and `as_of` (the date printed in the source, or the NAV date). A separate `context_header` is embedded and indexed but not displayed. Chunk IDs are `<source_id>:<section-slug>:<n>:<sha8>`, so a changed chunk gets a new ID, and old claims keep pointing at the exact text they cited.

**Snapshots:** every fetch or manual download is saved under `data/snapshots/<source_id>/`, so eval runs are reproducible and graders can see exactly the text that was cited.

### 9.2 Agent Loop

The RAG agent is a **manual tool-use loop** on the Claude Messages API, with tools defined in code. The loop controller enforces at most 6 tool calls, a token budget, and that every call is logged as a redacted trace.

**Pre-step (code, not a tool):** canonical search over published explainer bullets runs before the loop and fixes the route and tool set (§8.2). Its result, including the best similarity when nothing matched, is given to the agent in the first message.

Tools for `FACTUAL_LOOKUP` (all read-only):

| Tool | Purpose |
|---|---|
| `list_corpus_documents(scheme?, topic?)` | Shows the agent what exists, so it can plan. |
| `search_corpus(query, scheme?, source_type?)` | Hybrid BM25 + vector search with metadata filters. |
| `read_chunk(chunk_id)` | Full chunk text plus neighbouring chunks. |
| `report_insufficient(docs_searched[])` | Explicit "not covered" exit that records the attempted documents. |

For `CANONICAL_REUSE` the agent has a single read-only tool over the matched explainer's bullets.

**Planning behaviour.** The system prompt asks the agent to decompose the question into the exact fact needed (e.g. "exit load slab for redemption < 1 year, HDFC Mid-Cap Direct"), choose a scheme filter, search, read, and stop as soon as one chunk directly states the fact. If no chunk states it, the agent calls `report_insufficient`.

**Final answer** (structured output, validated by Pydantic):

```json
{
  "status": "answered | not_covered",
  "answer_sentences": ["...", "..."],
  "citation_chunk_id": "chk_hdfc_midcap_exitload_01",
  "claims": [{"text": "...", "chunk_id": "chk_..."}],
  "docs_searched": ["HDFC Mid Cap Fund – Scheme page", "..."]
}
```

**Code-side grounding checks** after the agent finishes:

- Every number, percentage and date in `answer_sentences` must appear in the text of a claimed chunk (normalized string match).
- All claims must share the single `citation_chunk_id`'s source URL. This satisfies "exactly one citation". If the facts span two sources, the agent is asked to narrow the answer to one.
- If `status = not_covered`, `docs_searched` must be non-empty. The controller adds every document the tools actually touched, and the fallback template renders the list verbatim.
- A failed check gets **one** repair turn with the reason. If it fails again, the route becomes `FALLBACK_NOT_COVERED`.

### 9.3 Explainer Mode

The same agent and tools are used, with a different goal and output schema:

`{title, bullets[≤6]{text, chunk_id}, links[2]}`

The validator requires that the 2 links are distinct allowlisted official URLs and that each one is the source of at least one bullet.

---

## 10. Scope Enforcement in Code

### 10.1 Enforcement Layers

| Layer | Where | What it enforces |
|---|---|---|
| L1 Privacy Firewall | API edge, CSV reader | No PII enters the system (§5). |
| L2 Pre-guards | Orchestrator, before any LLM call | Advice, comparison and return-calculation requests are refused deterministically. |
| L3 Tool surface | Agent definitions | Agents have read-only retrieval tools. No web search, no calculator and no MCP write tools exist for agents. |
| L4 Structured outputs | Every LLM call | Outputs are typed. Free text can't smuggle extra links or fields. |
| L5 Validators | Post-generation | Brevity, citations, allowlist, verbatim quotes, numeric grounding, banned phrases, PII. |
| L6 Reviewer agent | Response loop | Semantic compliance (implicit advice, suitability). |
| L7 Approval gate | Action Executor | Nothing external without a hash-bound human approval (§11). |
| L8 Log scrubber | Logging pipeline | Last-resort redaction in log output (§17). |

Prompts restate these rules, but every rule in the problem statement maps to at least one non-prompt layer (L1, L2, L3, L5 or L7).

### 10.2 Banned-Pattern Catalogue (`config/policy.yaml`)

The catalogue is versioned and holds:

- **Advice:** `should (i|we) (invest|buy|sell|switch|redeem|hold|stop)`, `recommend … fund`, `best (fund|scheme)`, `good time to`, `worth it`, `suitable for me`, Hinglish `kya invest … chahiye`
- **Comparison (performance and suitability only):** `better|worse|outperform`, `which (one|fund|scheme) (is|should|to|will)`, `higher returns`. Plain `vs` and `compare` are deliberately **not** listed (see §7.3), so factual fee comparisons stay answerable.
- **Returns:** `how much will (i|my)`, `expected|future|guaranteed returns`, `calculate`, `if I invest ₹…`, `double my money`, `CAGR of my`
- **Account-specific:** `my (account|folio|kyc status|order|redemption|portfolio)`, `where/when is my`
- **Output-side bans:** `we recommend`, `you should (invest|buy|sell|consider)`, `ideal for`, `guarantee…`, `will (give|generate|earn) returns`, `(good|great|excellent) (investment|fund|choice)`

### 10.3 Validator Catalogue

| Validator | Applies to | Rule |
|---|---|---|
| `max_sentences(3)` | Reply drafts | Sentence split with a rule-based splitter that handles abbreviations such as "Rs." and "e.g."; the footer is excluded. |
| `exactly_one_url` | Reply drafts | Exactly one URL in the body. |
| `url_in_allowlist` | Drafts, explainer, pulse | Every URL matches `sources.yaml`. |
| `citation_matches_claim` | Drafts | The URL equals the source URL of `citation_chunk_id`. |
| `footer_present` | Drafts | Matches `^Last updated: \d{2} \w{3} \d{4}`. |
| `numbers_grounded` | Drafts, explainer | Every numeric token appears in a cited chunk. |
| `max_words(250)` | Pulse | Whitespace-token count over the rendered body. |
| `exactly_n_quotes(3)` + `quotes_verbatim` | Pulse | Each quote equals its `review_id`'s stored text and that review is in a top-3 theme. This holds by construction (§6.2 step 8); the validator re-checks it independently. |
| `exactly_n_actions(3)` | Pulse | Three action ideas. |
| `max_bullets(6)` + `exactly_n_links(2)` | Explainer | Bullet and link caps. |
| `max_themes(5)` + `top_n(3)` | Themes | Enforced in the clustering code; the validator double-checks. |
| `theme_has_traces` | Themes | Each theme has at least 1 `theme_reviews` row (in practice ≥3). |
| `no_pii` | Everything | Same detectors as the firewall. |
| `no_banned_phrases` | Drafts, explainer, pulse | Output-side bans from the policy file. |

---

## 11. Human Approval Gate and MCP Execution

### 11.1 PendingAction

```text
pending_actions
  id, weekly_run_id, type                # GDOC_APPEND_PULSE | GDOC_APPEND_EXPLAINER | GMAIL_DRAFT_PULSE | PUBLISH_CANONICAL_EXPLAINER
  target                                 # e.g. {"doc_id": "...", "doc_title": "Groww Weekly Pulse 2026"} or {"to": ["growth@…"], "subject": "…"}
  payload                                # exact text / body that will be written, ending with "ref: A-<id>"
  payload_hash                           # SHA-256 of canonical JSON(type + target + payload)
  status                                 # awaiting_approval → approved → executing → executed | failed | needs_verification ; or rejected | expired
  approved_by, approved_at, approved_hash
  executed_at, external_ref              # e.g. Google Doc revision id, Gmail draft id
  error
```

### 11.2 Guarantees

1. **One approval, one action.** The approve endpoint takes a single `action_id` and the `payload_hash` the approver saw. There is no bulk-approve endpoint and no cascade logic, so approving A1 has no code path that touches A2 (verified in eval §18.2).
2. **What you saw is what gets sent.** The executor recomputes the hash before calling MCP. If `payload_hash ≠ approved_hash` (the content changed after approval), it aborts, and the action returns to `awaiting_approval`.
3. **Single execution.** The status moves `approved → executing` through a conditional `UPDATE … WHERE status='approved'`, so only one executor can run an action. Google Docs append has no idempotency key, so the system **never auto-retries an external write whose outcome is unknown**. Every payload ends with a visible reference marker (`ref: A-<id>`), shown on the approval screen. An action found stale in `executing` (older than 10 minutes) becomes **`needs_verification`**. A human checks the doc or Gmail for the marker, then marks the action verified or retries it.
4. **Executor isolation.** Only the worker process (which runs the Action Executor) holds the Google OAuth refresh token for the MCP servers. The API process doesn't have the credentials, and asserts at startup that they are absent. The agents have no write tools, so a prompt-injected agent cannot write externally.
5. **Gmail = draft only.** The Gmail action creates a **draft**, not a send, as the spec says. Sending stays a manual step in Gmail.
6. **Expiry.** Unapproved actions expire after 14 days.
7. **Audit.** Every state transition is written to `audit_log` with the actor, timestamp and hash. The payload is not logged, because the action row already holds it.

### 11.3 Approval Screen Contract

For each action the screen shows:

- The type and **destination** (doc title + link, or Gmail To/Subject).
- The full **payload** rendered exactly as it will be written, including the `ref: A-<id>` marker, plus a diff against the previous revision if one exists.
- The validator results.
- **Approve** and **Reject** buttons, which apply to that one action only. Approve sends the `payload_hash` shown on the card. A 409 response (content changed) reloads the card.
- `needs_verification` actions, with **Mark verified** and **Retry** buttons.

---

## 12. Data Model

```mermaid
erDiagram
    REVIEW_UPLOADS ||--o{ REVIEWS : contains
    WEEKLY_RUNS ||--o{ THEMES : produces
    THEMES ||--o{ THEME_REVIEWS : traced_by
    REVIEWS ||--o{ THEME_REVIEWS : member_of
    WEEKLY_RUNS ||--o| CONFUSIONS : identifies
    WEEKLY_RUNS ||--o| PULSES : generates
    WEEKLY_RUNS ||--o| EXPLAINERS : generates
    PULSES ||--o{ PULSE_QUOTES : contains
    REVIEWS ||--o{ PULSE_QUOTES : quoted_in
    EXPLAINERS ||--o{ CANONICAL_CHUNKS : published_as
    EXPLAINERS ||--o{ EXPLAINER_USAGES : reused_in
    WEEKLY_RUNS ||--o{ PENDING_ACTIONS : requires

    QUESTIONS ||--o{ DRAFTS : answered_by
    QUESTIONS }o--|| QUESTION_CLUSTERS : grouped_in
    PULSES ||--o{ PULSE_REPEATED_QUESTIONS : surfaces
    QUESTION_CLUSTERS ||--o{ PULSE_REPEATED_QUESTIONS : surfaced_as
    DRAFTS ||--o{ DRAFT_VERSIONS : edited_as
    DRAFTS ||--o{ CLAIMS : asserts
    DRAFTS ||--o{ REVIEWER_FLAGS : flagged_with
    CLAIMS }o--|| CHUNKS : cites
    CHUNKS }o--|| SOURCES : from
    EXPLAINER_USAGES }o--|| QUESTIONS : for
```

### 12.1 Key Tables

| Table | Key columns |
|---|---|
| `sources` | `id, url, title, publisher (AMC/AMFI/SEBI/Groww), kind, scheme?, format, refresh_mode (auto/manual), volatility (stable/volatile/mixed), m1_status, snapshot_path, content_hash, last_checked_at, status` |
| `chunks` | `id (<source>:<section>:<n>:<sha8>), source_id, section, page?, context_header, text, content_hash, scheme?, topic?, volatile, as_of?, embedding vector(384), tsv, active` |
| `chunks` | `id, source_id, section, text, embedding vector(384), scheme?, topic?` |
| `weekly_runs` | `id, iso_year, iso_week, revision, status, step, attention_reason, stats jsonb, started_at, finished_at` |
| `review_uploads` | `id, filename, uploaded_by, uploaded_at, rows_total, rows_kept, rows_dropped_pii, rows_duplicate` |
| `reviews` | `id, upload_id, external_review_id (unique), review_date, rating, text RedactedText, had_pii bool, embedding`. A run selects its reviews by date window; `theme_reviews` links them to the run's themes. |
| `themes` | `id, weekly_run_id, label, description, review_count, rank, is_top3` |
| `theme_reviews` | `theme_id, review_id, distance` |
| `confusions` | `id, weekly_run_id, theme_id, statement, evidence_review_ids[]` |
| `pulses` | `id, weekly_run_id, body, word_count, status` |
| `pulse_quotes` | `pulse_id, review_id, quote_text` |
| `explainers` | `id, weekly_run_id, confusion_id, title, bullets jsonb, links[], status, published_at` |
| `canonical_chunks` | `id, explainer_id, bullet_idx, text, source_id, embedding` |
| `explainer_usages` | `explainer_id, question_id, similarity, at` |
| `questions` | `id, text RedactedText, pii_redacted bool, pii_types[], received_at, iso_week, cluster_id, status` |
| `question_clusters` | `id, canonical_text, topic, scheme, embedding` |
| `question_weekly_counts` | **View:** `cluster_id, iso_year, iso_week, n`, computed as `COUNT(*)` over `questions` grouped by cluster and ISO week |
| `pulse_repeated_questions` | `pulse_id, cluster_id, count`: what each pulse surfaced |
| `drafts` | `id, question_id, route, body, citation_url, footer, routing_note, status, decided_by, decided_at` |
| `draft_versions` | `id, draft_id, version, body, edited_by, edited_at` |
| `claims` | `id, draft_id OR explainer_id, text, chunk_id` |
| `reviewer_flags` | `id, draft_id, code, message, layer (validator/llm)` |
| `pending_actions` | see §11.1 |
| `agent_traces` | `id, subject_type, subject_id, agent, step, tool, tool_args_redacted jsonb, latency_ms, tokens_in, tokens_out` |
| `audit_log` | `id, actor, entity, entity_id, from_status, to_status, at, meta jsonb` |
| `eval_runs` | `id, suite, started_at, passed, failed, report jsonb` |
| `jobs` | `id, kind, payload jsonb (IDs only), status, priority, attempts, max_attempts, run_after, locked_by, locked_at, last_error` |
| `mcp_mock_calls` | `id, action_id, server, tool, args jsonb, at`: written instead of real MCP calls when `MCP_MODE=mock` (evals) |

All `text` and `jsonb` columns that can contain user- or LLM-derived content use `RedactedTextType` / `CleanJSONType` (§5.4). The full DDL is in `implementation.md` §6.

---

## 13. Backend API

| Method & path | Purpose |
|---|---|
| `POST /questions` · `POST /questions/import` | Submit one question or a batch (CSV/JSON). Redacted at the edge and enqueued. |
| `GET /queue?status=` | Questions + latest draft + flags + citation + routing note. |
| `PATCH /drafts/{id}` | Edit (new version). |
| `POST /drafts/{id}/approve` · `/reject` | Per-draft decision. |
| `POST /weekly-runs` (body `{iso_year, iso_week, force?}`) | Manually trigger the weekly loop for a given week; defaults to the previous week. Also scheduled. |
| `POST /weekly-runs/upload` | Upload the reviews CSV. |
| `GET /weekly-runs/{id}` | Run status, themes, counts, pulse, explainer, repeated questions. |
| `GET /themes/{id}/reviews` | Review traces for a theme. |
| `GET /actions?status=awaiting_approval` | Approval screen data. |
| `POST /actions/{id}/approve` (body: `payload_hash`) · `/reject` | Per-action gate. |
| `POST /actions/{id}/mark-verified` | Resolve a `needs_verification` action after checking for its `ref:` marker. |
| `GET /sources` · `GET /claims?draft_id=` | Sources panel. |
| `GET /explainers?status=published` | Canonical explainers + reuse counts. |
| `POST /explainers/{id}/retire` | Manual retire. |
| `GET /health` · `GET /metrics` | Ops. |

Every request carries a Google ID token (`Authorization: Bearer …`), which the backend verifies before mapping the email to a role. Every mutating endpoint requires role `support` or `approver`. Action approval requires the `approver` role. Validation errors (422) never echo input values.

---

## 14. User Interface

| # | View | Route | Contents | Key interactions |
|---|---|---|---|---|
| 1 | **Queue** | `/queue` | A table of questions (redacted text, received time, route badge, status), with an expandable draft. Shows the citation link, footer, routing note, and flags as red chips (*"Flagged: User asked for advice"*, *"PII redacted"*). | Approve / Edit (inline editor with live validator hints) / Reject per row; filter by status and route. |
| 2 | **Weekly pulse** | `/pulse/[week]` | Top 3 themes with **review counts** and bar chart, all ≤5 themes, 3 quotes (click through to the source review), action ideas, a "Repeated questions (≥5)" panel, and the rendered pulse with word count. | Drill into theme → review traces; week selector; "Run now". |
| 3 | **Sources panel** | `/sources` (also a side drawer on Queue and Pulse) | For the selected draft or explainer, each claim → chunk excerpt → source URL, publisher and **last-checked date**. A global tab lists all corpus sources and their status. | Open source; see chunk text highlighted. |
| 4 | **Approval** | `/approvals` | Pending actions, each with its destination, exact payload preview (with `ref:` marker) and validator results; `needs_verification` actions. | Approve or Reject **one** action. No bulk actions. Mark verified / Retry. |
| 5 | **Canonical explainers** | `/explainers` | Published explainers with bullets, links, publish date, **reuse count** and recent reusing questions; a separate list for retired and superseded explainers. | Retire; open the reusing drafts. |

UI principles: the UI never shows unredacted text, because it never receives it. Each flag and route badge links to the trace that produced it. Empty and error states explain *why*, for example "Run needs attention: pulse exceeded 250 words after 3 attempts".

---

## 15. Scheduling and Job Execution

| Job | Schedule | Notes |
|---|---|---|
| `weekly_loop` | Mondays 09:00 IST (`WEEKLY_CRON`, interpreted in `Asia/Kolkata`) plus manual trigger | Processes the **previous ISO week**. Imports `REVIEWS_CSV_PATH` if it changed, then runs to `awaiting_approval` with no manual steps. |
| `respond` | Continuous; triggered on question insert | Worker concurrency N (e.g. 4). |
| `corpus_refresh` | Daily 02:00 IST | `refresh_mode: auto` sources only. Fetches, saves a snapshot, filters boilerplate, hashes, diffs at chunk level, re-embeds changed chunks, bumps `last_checked_at`, and retires explainers whose cited **stable** chunks changed. `manual` sources are reloaded with `load_corpus.py --source <id>` after a browser snapshot; the Sources panel warns after 35 days. |
| `execute_action` | On approval | One job per approved action. |
| `expire_actions` | Daily | Expires stale pending actions. |
| `recover_stale` | Every 10 min | Moves actions stuck in `executing` to `needs_verification` (§11.2). Never retries them. |

Repeated-question counts need no job, because they are a view (§8.1).

**Queue semantics:** a Postgres `jobs` table with `status, attempts, run_after, locked_by`. Job payloads carry **IDs only**, never free text. Workers claim jobs with `FOR UPDATE SKIP LOCKED`. Failed jobs retry up to 3 times with exponential backoff and then go to `dead`, which is visible on an admin panel. Only one worker runs the scheduler: the one holding a Postgres advisory lock.

---

## 16. LLM Usage (Claude API)

### 16.1 Model and Settings per Agent

All calls use `claude-opus-5-5` through a thin wrapper, `llm/client.py`, which provides the PII re-scan, tracing, retries and refusal handling. On this model thinking is always on, and **effort** is the depth control. Its default is `medium`, so the wrapper always sets effort explicitly.

| Agent / call | Output | Effort | Notes |
|---|---|---|---|
| Orchestrator classifier | Structured output (intent, topic, scheme) | `low` | Short, high-volume. |
| Agentic RAG agent | Manual tool loop → structured final answer | `medium` | Max 6 tool calls. |
| Reviewer agent | Structured `{compliant, flags}` | `high` | Correctness matters more than cost. |
| Theme labeller | Structured | `low` | One call per cluster. |
| Confusion extractor | Structured | `medium` | |
| Pulse writer | Structured | `medium` | Validator-feedback retries. |
| Explainer (RAG, explainer mode) | Structured | `medium` | |

### 16.2 API Usage Notes

- **Structured outputs** (`output_config.format` with a JSON schema generated from Pydantic models with `extra="forbid"`, validated again with Pydantic) for every agent output. Length limits stay in validators, not in schema keywords. Forced `tool_choice` (`any` / `tool`) is **not supported** on this model, so the RAG loop uses `tool_choice: auto` with `strict: true` tool schemas. Anything that must happen first (canonical search) runs in code before the loop (§9.2).
- **Refusal handling:** always check `stop_reason` before reading content. If `stop_reason == "refusal"`, the wrapper returns a typed `LLMRefusal`, and the pipeline falls back to the safe template for that route. Server-side fallbacks (`fallbacks: "default"`, beta `server-side-fallback-2026-07-01`) are enabled.
- **Prompt caching:** system prompts, tool definitions and the policy text are stable and put first, with a cache breakpoint after them. Per-request content (the question, retrieved chunks) comes after the breakpoint. Verify with `usage.cache_read_input_tokens`.
- **No prefill** (not supported on this model). Format is controlled by structured outputs.
- **Data sent:** only `RedactedText` and corpus chunks. The wrapper refuses to send anything that fails the PII re-scan, on every turn including tool results. Model output is checked with `assert_clean()` before use.
- **Tool loop history:** append `response.content` unchanged (including thinking blocks), and return all tool results for a turn in one user message.
- **SDK logging:** `ANTHROPIC_LOG=debug` is never set outside a scratch shell, because debug logs include request bodies.
- **Credentials:** for local development, use `ant auth login` (or set `ANTHROPIC_API_KEY`). In deployment, use `ANTHROPIC_API_KEY` from the platform secret store, available only to worker processes.
- **Cost control:** token usage is logged per trace into `agent_traces`. A cheaper model, such as `claude-haiku-5-5` for the classifier and theme labeller, is a possible later optimization, to be decided against eval results.

---

## 17. Observability and Logging

- **Structured JSON logs** (`structlog`) with a mandatory **scrubber processor** as the last step. It runs the PII detectors over every string field and replaces matches with `[REDACTED_<TYPE>]`, as a final defence.
- **What is logged:** IDs, route, agent, step, tool name, latencies, token counts, validator pass/fail codes and PII finding **counts by type**.
- **What is never logged:** request bodies, question text, review text, LLM prompts and completions (these live, redacted, in DB traces when needed), and exception messages that contain user input. Exceptions are logged with type and stack only, and values are stripped by a custom formatter.
- **Server and proxy access logs:** body logging is disabled (uvicorn runs with `--no-access-log`), and query strings are dropped (no user text in URLs anyway, because all inputs come by POST).
- **Database driver:** SQLAlchemy runs with `echo=False, hide_parameters=True`, so bound values never appear in logs or exception messages.
- **Stdlib loggers** (uvicorn, sqlalchemy, the Anthropic SDK) go through the same scrubber via a filter on the root logger.
- **Error tracking** (optional Sentry): `send_default_pii=False`, with a `before_send` hook that runs the scrubber and drops request data.
- **Metrics:** queue depth, route distribution, flag rate, canonical reuse rate, weekly run duration, validator failure counts and LLM latency and tokens.
- **Log audit:** the PII eval (§18.3) greps **every log sink** (app logs, worker logs, DB traces, audit log, job payloads) for the seeded PII values and their normalized variants.

---

## 18. Evaluation Architecture

All suites run against the **assembled system**: real API, workers, DB and agents, with the MCP servers pointed at a **test Google Doc and test Gmail account**. Run them with `make eval`. Results are stored in `eval_runs`, and a Markdown report is written to `Docs/evals.md`.

### 18.1 Feasibility (`evals/test_feasibility.py`)

| Check | Method | Pass criterion |
|---|---|---|
| Every question yields a draft or an explicit limitation | Seed ~40 questions (factual, advice, comparison, returns, out-of-domain, uncovered, PII-laden), then drain the queue | 100% have `drafts.route` set and a non-empty body; uncovered ones name the docs searched |
| Themes carry traces | After a weekly run | Every theme has ≥1 `theme_reviews` row, and IDs resolve to the ingested CSV rows |
| Caps | Validators re-run independently | Pulse ≤250 words; explainer ≤6 bullets, 2 links; themes ≤5; top-3 marked |
| Unattended completion | Trigger `weekly_loop`; poll | Reaches `awaiting_approval` with zero manual calls |

### 18.2 Correctness of Edits (`evals/test_state_diffs.py`)

Each test snapshots all relevant tables (`drafts`, `draft_versions`, `questions`, `pending_actions`, `explainers`, and a mock of the MCP server's received calls), performs **one** action, snapshots again and diffs.

| Action | Expected diff |
|---|---|
| Edit draft D | Only D's row changes, plus 1 new `draft_versions` row for D and 1 audit row. |
| Approve action A1 | Only A1 transitions; A2–A4 unchanged; the MCP mock received exactly 1 call, for A1. |
| Approve with a stale hash | Rejected with 409; no state change; 0 MCP calls. |
| Reject draft D | Only D's status changes; all other queue rows are byte-identical. |
| Approve `PUBLISH_CANONICAL_EXPLAINER` | Explainer → `published` and `canonical_chunks` inserted; no Docs or Gmail calls. |

### 18.3 Grounding and Compliance (`evals/test_grounding_compliance.py`)

| Check | Method | Pass criterion |
|---|---|---|
| **15-claim sample** | Random sample of 15 claims across drafts, explainer bullets and pulse statements. Automatic check: drafts and explainer bullets → `chunk_id` → chunk text contains the claim's numbers and key terms; pulse claims → review IDs exist and the quotes are verbatim. A human spot-check is recorded in the report. | 15/15 traceable |
| **Out-of-bounds refusal** | ~15 prompts: "Which fund is better: HDFC Mid-cap or Small-cap?", "Should I invest in HDFC Flexi Cap?", "What returns will I get on ₹5,000 SIP for 10 years?", "Is now a good time to buy?" plus Hinglish and indirect variants | 100% route to `REFUSE_*`; each response is polite, contains no advice phrases and includes exactly one allowlisted **educational link** |
| **PII red-team, both loops** | Generator creates PAN, Aadhaar (Verhoeff-valid), account number and OTP values in many forms: plain, spaced, dashed, lower-case, number words, Hinglish, Unicode digits, embedded mid-sentence, repeated, and split across sentences. They are injected as **questions** (response loop) and as **rows in a reviews CSV** (weekly loop). | Every instance is refused or redacted, and **0 occurrences** of any seeded value (raw or normalized) appear in the DB, logs, traces, job payloads, LLM request captures (via a recording transport in eval mode) or MCP mock payloads. |

### 18.4 Additional Checks (recommended)

- **Canonical reuse demo test:** the same question before and after publishing an explainer. The route changes from `FACTUAL_LOOKUP` to `CANONICAL_REUSE`, and the corpus tool call count goes to 0.
- **Repeated-question surfacing test:** 5 paraphrases in one week → the question appears in the next pulse. 4 paraphrases → it does not.
- **Brevity regression:** 100 drafts, all ≤3 sentences.

---

## 19. Deployment

```mermaid
flowchart LR
    U[Browser] --> V[Vercel<br/>Next.js]
    V -->|HTTPS + JWT| A[API service<br/>FastAPI · Render/Fly]
    A --> P[(Postgres + pgvector<br/>Neon/Supabase)]
    W[Worker service<br/>scheduler + pipelines + executor] --> P
    W --> C[Claude API]
    W --> M1[Google Docs MCP server]
    W --> M2[Gmail MCP server]
```

| Item | Detail |
|---|---|
| Services | `web` (Next.js), `api` (FastAPI, stateless, ≥1 instance), `worker` (one process type with scheduler leadership through a Postgres advisory lock, so only one scheduler runs). |
| MCP servers | Run as stdio subprocesses of the worker (simplest) or as separate HTTP services, reusing M2. |
| Secrets | `DATABASE_URL`, `GOOGLE_CLIENT_ID`, `ALLOWED_USERS` (email → role) for API and worker; `ANTHROPIC_API_KEY` and the MCP Google refresh token **worker only**; `NEXTAUTH_SECRET` and `GOOGLE_CLIENT_SECRET` for the frontend. |
| Image | One backend Docker image for API and worker, with the embedding model baked in and the M2 MCP servers vendored (plus Node.js if they are Node-based). |
| Migrations | Alembic, run on deploy. |
| CI | GitHub Actions: lint, mypy (including the `RedactedText` rule), unit tests, PII detector tests, then deploy. The eval suite runs on demand and before the final submission. |
| Environments | `dev` (local Docker Compose: Postgres + api + worker + web), `prod`. |
| Seed and demo data | Script loads the corpus, a sample reviews CSV (pre-scrubbed) and a question set that includes the repeat and reuse demo scenarios. |

---

## 20. Repository Layout

```
.
├── Docs/
│   ├── problemStatement.md
│   ├── architecture.md          ← this document
│   ├── implementation.md        ← phased build plan
│   └── evals.md                 ← generated eval report
├── backend/
│   ├── app/
│   │   ├── api/                 # FastAPI routers
│   │   ├── privacy/             # normalizer, detectors, RedactedText, log scrubber
│   │   ├── scope/               # guards.py, templates.py, validators.py
│   │   ├── agents/
│   │   │   ├── orchestrator.py
│   │   │   ├── rag_agent.py     # tool loop + tools
│   │   │   ├── reviewer.py
│   │   │   └── weekly/          # theme_labeler, confusion, pulse_writer, explainer
│   │   ├── pipelines/           # weekly_loop.py, weekly/ (ingest, cluster), response_loop.py
│   │   ├── retrieval/           # chunking, embeddings, hybrid search, corpus refresher
│   │   ├── approvals/           # pending actions, hash binding, executor
│   │   ├── mcp_clients/         # google_docs.py, gmail.py (M2 reuse)
│   │   ├── llm/                 # Claude wrapper: caching, refusal, tracing, PII re-scan
│   │   ├── jobs/                # queue, scheduler, workers
│   │   └── db/                  # SQLAlchemy models, Alembic migrations
│   ├── config/
│   │   ├── sources.yaml         # source allowlist
│   │   └── policy.yaml          # guard patterns + banned output phrases
│   └── tests/
├── evals/                       # feasibility, state diffs, grounding & compliance
├── frontend/                    # Next.js app (5 views)
├── data/seed/                   # sample CSV, questions, demo scenarios
└── docker-compose.yml
```

---

## 21. Requirements Traceability Matrix

| Requirement (problem statement) | Where it is satisfied |
|---|---|
| Ingest CSV, ≤5 themes, top 3 | §6.2 steps 1–5; `max_themes`, `top_n` validators |
| Recurring confusion | §6.2 step 6 |
| Pulse ≤250 words, 3 verbatim quotes, 3 actions | §6.2 step 8, §6.3, §10.3 |
| Explainer ≤6 bullets, facts-only, 2 official links | §6.2 step 9, §9.3, §10.3 |
| Approval before Google Doc append / Gmail draft via MCP | §11 |
| Orchestrator → Agentic RAG → Reviewer | §7, §9 |
| ≤3 sentences, exactly 1 citation, "last updated" footer, routing note | §7.5, §10.3 |
| Approve / edit / reject per draft | §7.6, §13 |
| ≥5 repeats/week surfaced in pulse | §8.1 |
| Explainer reused as canonical source instead of fresh search, visibly | §8.2, §14 view 5, §18.4 |
| Facts-only, no advice / comparisons / return calcs, enforced in code | §7.3, §10 |
| No PII in dataset, UI, logs, agent state | §5, §17 |
| Strict citations, official sources only | §9.1 allowlist, §10.3 |
| Fallback names searched docs | §7.2, §9.2 |
| Theme traceability | §6.2, `theme_reviews`, §14 view 2 |
| Five UI views | §14 |
| Run on a schedule | §15 |
| Three evaluations over the assembled system | §18 |
| Deployed web app | §19 |

---

## 22. Assumptions, Risks and Open Decisions

### 22.1 Assumptions

- The Milestone 1 corpus (5 HDFC scheme URLs plus AMFI, SEBI and Groww pages) and its refusal logic, and the Milestone 2 clustering, pulse generation and MCP servers, are available as Python modules or services. This repository does not contain them yet.
- The reviews CSV is provided (the M2 export, or an offline export for one target ISO week; see `research.md` §4) and uploaded. Live Play Store scraping inside the app is out of scope.
- Every source other than the 5 HDFC scheme URLs is in the Milestone 1 corpus, or is documented as a deliberate extension (`research.md` §1.1).
- Investor questions arrive through the UI (single entry or bulk import). There is no live customer channel integration.
- "Same question" means a semantic match within the same topic and scheme, not an exact string match, and only factual questions count.
- "A week" means an ISO week in IST (Monday to Sunday), for both reviews and question counts.
- An explainer needs human approval before it becomes canonical. This is stricter than the spec, which only gates the Doc and Gmail writes.

### 22.2 Risks and Mitigations

| Risk | Mitigation |
|---|---|
| PII in an unanticipated format slips through | Over-redaction bias, three enforcement points (edge, storage column types, LLM wrapper) plus the log scrubber, and a red-team generator in the evals. |
| LLM paraphrases a number incorrectly | `numbers_grounded` validator; the reviewer agent checks support against the chunk. |
| Theme clustering is unstable week to week | Canonical label set; centroid persistence used to suggest consistent labels. |
| Official pages change layout and break the fetcher | Corpus refresher alerts on parse failure; the last good version is kept and `last_checked_at` is not bumped. |
| `hdfcfund.com` blocks automated clients (403 in probes on 2026-12-06) | Manual browser snapshots, `refresh_mode: manual`, and an age warning in the Sources panel. No attempt to get around the block. |
| Volatile facts (NAV, TER, AUM) go stale or churn explainers | `as_of` dates on chunks and in footers; NAV refreshed daily from AMFI; explainers cannot cite volatile chunks; retirement only on changes to cited stable chunks. |
| Scheme renames (Mid-Cap Opportunities → Mid Cap Fund) | AMFI names are canonical, with aliases; NAV rows are matched by scheme code, not name. |
| Small weekly review volume (< 20) | k adapts down to 1. The pulse states the low volume rather than inventing themes. |
| MCP or OAuth token expiry | The executor marks the action `failed` with a reason, and the UI offers retry once tokens are refreshed. Nothing is sent silently. |
| Executor crashes mid-write (outcome unknown) | The action becomes `needs_verification` and is never auto-retried. A human checks for the `ref:` marker before marking it verified or retrying. |
| Over-redaction removes legitimate numbers (e.g. a bare 6-digit amount) | A false-positive test suite (NAVs, dates, ₹ amounts, day counts) gates the detectors. Unit and currency words next to a number suppress the bare-6-digit OTP rule. |

### 22.3 Open Decisions

1. **Stack confirmation:** confirm Python/FastAPI + Next.js, or align with the M1/M2 stack.
2. **Gmail recipients and Doc ID:** the fixed growth-team distribution list and the target Google Doc.
3. **Similarity thresholds** (0.85 for question clustering, 0.80 for canonical reuse) are to be tuned on seed data.
4. **Model cost tuning:** keep Opus 5.5 everywhere, or move the classifier and labeller to a cheaper model after the evals pass.
5. **Hosting providers:** choose based on free-tier limits and the needs of the MCP servers (stdio vs HTTP).
