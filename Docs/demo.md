# Demo script (about 8 minutes)

Run it against the deployed app (`Docs/deploy.md`) or locally (`README.md`). Have a reviews CSV ready (`data/incoming/reviews-*.csv`; one week is enough, e.g. 2026-W48) and be signed in as an **approver**.

| # | Do | Say / show |
|---|---|---|
| 1 | Open **Support Queue**. Submit: "What is exit load in a mutual fund?" | A cited draft appears: at most 3 sentences, exactly one official link, a "last updated" footer, and the routing note (Orchestrator → Agentic RAG → Reviewer). |
| 2 | Submit "Which mutual fund should I invest in?" and "Where is my redemption money?" | Refused by code, not by the model: no advice, no account lookup. The draft still carries one educational link. |
| 3 | Submit "I can't log in to the Groww app" | The fixed troubleshooting reply with **no LLM call** (route `APP_TROUBLE`). |
| 4 | Submit "My PAN is ABCDE1234F, how do I complete KYC?" | The PAN is redacted at the edge ("PII removed from question" flag); it appears nowhere, including the logs. |
| 5 | Edit one draft, approve another, reject a third | Human gate: nothing leaves without a person. |
| 6 | Submit the exit-load question five times, phrased differently | Five questions, one cluster. |
| 7 | **Weekly Pulse** → upload the reviews CSV → run the week | At most 5 themes, top 3 flagged, a ≤250-word pulse with 3 verbatim quotes and 3 actions. Click a theme: the reviews it was built from (traceability). The five repeated questions appear under "Repeated questions". |
| 8 | **Approvals** | Exactly what will be written and where (Google Doc heading, Gmail recipient and the email as it will look). Approve each action: Docs append and Gmail **draft** (nothing is sent). A stale hash is refused with 409. |
| 9 | **Canonical Explainers** | The explainer that was just published, its two official links, and its reuse count. |
| 10 | Back in the queue, ask the explainer's question | Route **Canonical Reuse** with the explainer code: the two loops are connected. |
| 11 | **Sources** | Every citable page with its last-checked date; nothing outside the allowlist can be cited. |

Evaluations to mention (all in `Docs/evals.md`, run with `make eval`): feasibility, state diffs (edits and approvals change exactly the rows they should), and grounding/compliance (15-claim sample, refusal matrix, PII red team).
