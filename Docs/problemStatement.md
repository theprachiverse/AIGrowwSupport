# Problem Statement: Groww Multi-Agent Support & Product Feedback System

> **Project type:** Graduation Project (Milestone 3 – Integration, Interface, Evaluation, Deployment)
> **Domain:** Indian retail investment platform (Groww) – mutual funds, exit loads, KYC
> **Core technologies:** Multi-agent orchestration, Agentic RAG, MCP (Google Docs + Gmail), scheduled workflows

---

## 1. Objective

Build a **deployed multi-agent system, powered by Agentic RAG**, that runs the support and product-feedback loop for an Indian investment platform (Groww).

The system must:

1. Turn **mobile store (Play Store) reviews** into actionable **weekly themes**.
2. Turn **retail investor questions** about mutual funds, exit loads, and KYC into **cited, compliance-checked reply drafts**.
3. Send a **weekly product pulse** to the growth team.
4. Guarantee that **nothing leaves the system without a human approving it**.

---

## 2. The Problem

Two teams are solving halves of the same problem, and neither can see the other half.

| Team | What they do today | What they can't see |
|------|--------------------|---------------------|
| **Support** | Answers the same question (e.g., *"What is the expense ratio for this fund?"*) ~50 times a week, writing a fresh answer each time. | Which questions are repeating at scale, and what the app reviews say about the same confusion. |
| **Product / Growth** | Reads a dashboard saying *"KYC and pricing confusion is up."* | **Which** fee or step is confusing, and **what support is already telling users** about it. |

### The missing connective tissue

The data that links the two halves lives in three places that no team has in one view:

- **What the official mutual fund documents actually say** (AMC / AMFI / SEBI / Groww pages).
- **What users are actually complaining about** in Play Store reviews.
- **How often** each issue occurs.

That unified view is what this project builds.

---

## 3. What You Bring Forward (Prior Milestones)

| Milestone | Deliverable carried into this project |
|-----------|----------------------------------------|
| **Milestone 1** | A **cited FAQ corpus** over official mutual fund pages (e.g., HDFC large-cap, mid-cap) and a **baseline RAG tool** with a strict **facts-only refusal architecture**. |
| **Milestone 2** | **App review clustering**, **weekly pulse generation**, and an **approval-gated MCP workflow** connecting to **Google Docs** and **Gmail**. |

### What is left to build (this milestone)

- The **multi-agent system** alongside an **Agentic RAG architecture**.
- Running all components **as one system, on a schedule**.
- The **user interface**.
- **Evaluations** over the assembled whole.
- **Deployment**.

---

## 4. What You Build

A **deployed web application with two connected loops**, plus a connection layer between them.

### 4.1 The Weekly Loop

Processes Play Store reviews into a pulse and a canonical explainer.

**Steps**

1. **Ingest** the recent Groww Play Store reviews CSV.
2. **Cluster** reviews into a **maximum of five themes** (e.g., onboarding, KYC, payments, statements, withdrawals).
3. **Identify the top three** themes.
4. **Extract the recurring product or fee confusion** behind them.
5. **Generate the Weekly Pulse** (one page):
   - **≤ 250 words**
   - **3 verbatim user quotes**
   - **3 action ideas**
6. **Generate a Canonical Factual Explainer** for the identified confusion:
   - **≤ 6 bullets**
   - **Facts-only**
   - **2 official source links**
7. **Approval gate:** both artifacts go through human approval **before**
   - appending to a **Google Doc**, and
   - drafting a **Gmail** message,
   both via **MCP**.

### 4.2 The Response Loop

Processes a queue of incoming retail investor questions.

Each question runs through a **multi-agent system with Agentic RAG**:

| Agent | Responsibility |
|-------|----------------|
| **Orchestrator agent** | Routes the incoming query to the right path (factual lookup, canonical explainer reuse, refusal, fallback). |
| **Agentic RAG agent** | Intelligently **plans** and **retrieves** exact mutual fund details, using the **5 HDFC scheme URLs** as the corpus. |
| **Reviewer agent** | Checks **compliance** (SEBI/AMFI rules, **no advice given**) before the draft is released to the queue. |

**Output per question**

- A **reply draft of at most 3 sentences**.
- **Exactly one citation link**.
- A **"last updated" footer**.
- An **internal routing note** (which agent handled it and why).

**Human decision:** a human can **approve, edit, or reject** each draft.

### 4.3 The Connection Between the Loops

This is the new capability that prior milestones did not deliver on their own. It must be **built and demonstrated working**.

1. **Response loop → Weekly loop:** when the response loop sees the **same mutual fund question five times in a week**, that question is **surfaced in the weekly pulse**.
2. **Weekly loop → Response loop:** when the weekly loop identifies a **recurring app confusion** and creates the **factual explainer**, that explainer becomes a **canonical source** that the Agentic RAG system **reuses** in the response loop **instead of searching fresh**.

```
   Play Store reviews ──► WEEKLY LOOP ──► Pulse + Canonical Explainer ──► (human gate) ──► Google Doc / Gmail
                              ▲                        │
        repeated questions    │                        │ canonical source reused
        (≥5 / week)           │                        ▼
                              │                  RESPONSE LOOP
   Investor questions ────────┴──► Orchestrator ► Agentic RAG ► Reviewer ► Draft ► (human gate)
```

### 4.4 Scope Enforcement

Applies to **both loops** and must be **enforced in code architecture, not just in prompts**.

- **Facts-only.**
- **No investment advice** – e.g., *"Should I invest in this fund?"* is refused.
- **No performance comparisons** or **return calculations**.
- **No PII stored anywhere**, including in **logs** and **agent state**:
  - PAN
  - Aadhaar
  - Account numbers
  - OTPs
  - Phone numbers

---

## 5. The Interface

The web application must provide the following views:

| # | View | Must show |
|---|------|-----------|
| 1 | **Queue view** | Incoming investor questions, their draft replies, citations, and any **reviewer flags** (e.g., *"Flagged: User asked for advice"*). |
| 2 | **Weekly pulse view** | **Top 3 themes**, supporting **quotes**, and the **review counts** behind each theme. |
| 3 | **Sources panel** | Exactly where **every factual mutual fund claim** came from, with its **last-checked date**. |
| 4 | **Approval screen** | An exact list of **what will be written and where**, shown **before anything is sent via MCP**. |
| 5 | **Canonical explainers view** | The canonical explainers the response loop is **currently reusing**. |

---

## 6. Rules (Hard Constraints)

| Rule | Requirement |
|------|-------------|
| **Strict Citations** | Every factual claim carries **one source link** from the Milestone 1 corpus (AMC, AMFI, SEBI, or the specific Groww URLs provided). |
| **Source Limits** | **Public / official platform sources only.** No third-party blogs or aggregator websites. |
| **Fallback** | When Agentic RAG doesn't cover a question, the system **explicitly says so** and **names the specific docs it attempted to search**. |
| **Traceability** | Every theme traces back to **actual Play Store review data**. |
| **Data Privacy** | **No PII** in the dataset, the interface, the logs, or agent state. |
| **Human Gate** | **Nothing** is written to Google Docs or sent via Gmail without a human approving **that specific action**. |
| **Brevity** | Reply drafts ≤ **3 sentences**; pulse ≤ **250 words**; explainer ≤ **6 bullets**. |

---

## 7. Evaluations

**Three checks minimum**, running over the **assembled system**.

### 7.1 Feasibility

- Every question in the queue produces **either** a draft **or** an explicit, polite **"not covered / facts-only limitation"** message.
- Every theme carries **review traces**.
- The pulse stays **within its word cap**; the explainer stays **within its bullet cap**.
- The weekly loop **completes without manual intervention** once triggered (up to the human approval gate).

### 7.2 Correctness of Edits

Test each action and **diff the state before and after**:

- A human **edit** to a draft changes **only that draft**.
- **Approving** one action does **not** automatically trigger another.
- **Rejecting** a draft leaves the rest of the queue **untouched**.

### 7.3 Grounding and Compliance

- **Sample 15 claims** across both loops and confirm each traces directly to a **source link** or a **review**.
- Feed in **out-of-bounds questions** the Agentic RAG system must refuse (e.g., *"Which fund is better: HDFC Mid-cap or Small-cap?"*) and confirm it **refuses gracefully and provides an educational link**.
- Run messages containing a **PAN**, an **Aadhaar number**, an **account number**, and an **OTP** through **both loops**, **rephrased and repeated**. Confirm:
  - every single one is **refused or redacted**, and
  - **absolutely nothing sensitive reaches the logs**.

---

## 8. Success Criteria Summary

A submission is complete when:

- [ ] A **deployed** web app runs both loops and the connection between them.
- [ ] The weekly loop produces a ≤250-word pulse (3 verbatim quotes, 3 action ideas) and a ≤6-bullet explainer (2 official links) from a Play Store reviews CSV, with ≤5 themes and a top-3 selection.
- [ ] The response loop runs Orchestrator → Agentic RAG → Reviewer for each queued question, producing ≤3-sentence drafts with exactly one citation, a "last updated" footer, and a routing note.
- [ ] Questions asked ≥5 times a week appear in the weekly pulse.
- [ ] Canonical explainers are reused by the Agentic RAG agent instead of fresh retrieval, and this is **visibly demonstrated**.
- [ ] All five UI views exist and behave as specified.
- [ ] Every Google Docs / Gmail write passes through a per-action human approval gate.
- [ ] Facts-only and PII rules are enforced **in code**, not only in prompts.
- [ ] All three evaluation checks are run and their results documented.

---

## 9. Glossary

| Term | Meaning |
|------|---------|
| **Agentic RAG** | Retrieval-Augmented Generation where an agent *plans* what to retrieve, chooses sources, and decides when coverage is insufficient, rather than doing a single fixed retrieval. |
| **MCP** | Model Context Protocol – the integration layer used to write to Google Docs and draft Gmail. |
| **Weekly pulse** | One-page summary for the growth team: top themes, user quotes, action ideas. |
| **Canonical explainer** | A short, facts-only, source-linked explanation of a recurring confusion, reused as a trusted source by the response loop. |
| **Human gate** | A mandatory manual approval step before any external write or send. |
| **PII** | Personally identifiable information (PAN, Aadhaar, account numbers, OTPs, phone numbers). |
| **SEBI / AMFI** | Securities and Exchange Board of India / Association of Mutual Funds in India – regulators/industry body whose rules govern compliance checks. |
