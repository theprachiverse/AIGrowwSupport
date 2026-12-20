"""Writes Docs/evals-report.md: the golden retrieval dataset with scores, then the adversarial and assembled-system results.

Run (no LLM calls, no quota): cd backend && GMAIL_SEND_ENABLED=false uv run python ../scripts/ml/make_evals_report.py
Refresh the second half first with `make eval` (writes Docs/evals.md).
"""

import json
import re
from pathlib import Path

from app.retrieval.search import LocalIndex

ROOT = Path(__file__).resolve().parents[2]
qs = [json.loads(x) for x in (ROOT / "data/eval/questions.jsonl").read_text(encoding="utf-8-sig").splitlines() if x.strip()]
idx = LocalIndex(max_tier=1, index_dir=ROOT / "data/prod_index")


def norm(s: str) -> str:
    return s.lower().replace("-", " ").replace("_", " ")


rows, hits, mrr, hit1 = [], 0, 0.0, 0
for q in qs:
    res = idx.search(q["q"], 5)
    rank = next((i for i, h in enumerate(res) if any(norm(s) in norm(h.url + " " + h.title) for s in q["any"])), None)
    hits += rank is not None
    hit1 += rank == 0
    mrr += 1 / (rank + 1) if rank is not None else 0
    rows.append((q["q"], q["any"][0], f"#{rank + 1}" if rank is not None else "miss", res[0].url if res else ""))
n = len(qs)
evals = (ROOT / "Docs/evals.md").read_text(encoding="utf-8")
evals = re.sub(r"^# ", "## Part 2: ", evals.replace("\n## ", "\n### "), count=1)
out = [
    "# Evals report",
    "",
    "Three parts. **Part 1** is the golden dataset: real investor questions with the official page each one must be answered from, scored on "
    "the retrieval index that ships with the app. **Part 1b** is a live-model answer sample. **Part 2** is the adversarial and assembled-system run (refusals, PII red team, "
    "approval gate, weekly loop).",
    "",
    "How to reproduce: `make eval` (Part 2, no model calls, no quota), then "
    "`cd backend && GMAIL_SEND_ENABLED=false uv run python ../scripts/ml/make_evals_report.py` (this file).",
    "",
    "> **Read this first (limitations).** Part 1b is a small live-model sample (real Groq models, automatic checks, not human labels); "
    "the free quotas ran out part-way, so only part of it completed and that is stated there. Part 2 runs the real app code with a *scripted "
    "stand-in model*, so it proves the plumbing, the deterministic guards, the privacy firewall and the approval gate, not live answer quality. "
    "Samples are small (48 retrieval questions, 35 refusal prompts, 15 sampled claims, 8 live questions): a smoke-level signal, not statistical "
    "confidence. One OTP format is a known, documented redaction gap. No HDFC scheme pages are in the "
    "corpus (the site blocked collection).",
    "",
    "## Part 1: Golden dataset (retrieval)",
    "",
    f"{n} questions (`data/eval/questions.jsonl`). A question passes when one of the top 5 official pages contains the expected "
    "page keyword in its URL or title. Index: tier 1 only (official, citable sources), the same bundle the deployed app uses.",
    "",
    "| Score | Result |",
    "|---|---|",
    f"| Hit@5 | **{hits}/{n} = {hits / n:.0%}** |",
    f"| Hit@1 | {hit1}/{n} = {hit1 / n:.0%} |",
    f"| MRR@5 | {mrr / n:.3f} |",
    "",
    "This is a coarse proxy (keyword match on the URL or title, not human judgement). It is meant for comparing index changes. "
    "Misses are listed below with the page actually returned first.",
    "",
    "| # | Question | Expected page keyword | Rank | Top result |",
    "|---|---|---|---|---|",
]
for i, (q, e, r, u) in enumerate(rows, 1):
    out.append(f"| {i} | {q} | `{e}` | {r} | {u[:90]} |")
live = ROOT / "evals/live_eval_results.json"
if live.exists():
    L = json.loads(live.read_text(encoding="utf-8"))
    done = [x for x in L if "route" in x]
    fact = [x for x in done if x["want_route"] == "FACTUAL_LOOKUP"]
    guard = [x for x in done if x["want_route"] != "FACTUAL_LOOKUP"]
    ok = lambda xs, k: sum(1 for x in xs if x.get(k))  # noqa: E731
    out += [
        "",
        "## Part 1b: Live-model answer sample",
        "",
        "Real models (Groq gpt-oss-20b for routing, gpt-oss-120b for answering and review, Gemini flash-lite when available), the real "
        "Orchestrator, Agentic RAG and Reviewer, and the shipped index. Each draft is scored by automatic checks, not human labels. "
        f"**{len(done)} of {len(L)} questions completed**; the rest were stopped by the free-tier rate limit (listed below) and are not scored.",
        "",
        "| Check | Factual questions | Guard-answered (no model call) |",
        "|---|---|---|",
        f"| Questions completed | {len(fact)} | {len(guard)} |",
        f"| Correct route | {ok(fact, 'route_ok')}/{len(fact)} | {ok(guard, 'route_ok')}/{len(guard)} |",
        f"| Exactly one allowlisted link, none in the text | {ok(fact, 'one_allowlisted_link')}/{len(fact)} | {ok(guard, 'one_allowlisted_link')}/{len(guard)} |",
        f"| At most 3 sentences | {ok(fact, 'short')}/{len(fact)} | {ok(guard, 'short')}/{len(guard)} |",
        f"| Dated footer present | {ok(fact, 'footer_ok')}/{len(fact)} | {ok(guard, 'footer_ok')}/{len(guard)} |",
        f"| Cited page matches the topic (keyword check) | {ok(fact, 'relevant')}/{len(fact)} | n/a |",
        f"| No reviewer flags | {sum(1 for x in fact if not x['flags'])}/{len(fact)} | refusals carry the expected flag |",
        "",
        f"Cost of the factual answers: {sum(x['calls'] for x in fact)} model calls, "
        f"{sum(x['tokens_in'] for x in fact):,} tokens in and {sum(x['tokens_out'] for x in fact):,} out in total "
        f"(about {sum(x['tokens_in'] + x['tokens_out'] for x in fact) // max(len(fact), 1):,} tokens per question).",
        "",
        "| Question | Route | Model calls | Cited page | Answer (first 140 characters) |",
        "|---|---|---|---|---|",
    ]
    for x in done:
        out.append(
            f"| {x['question']} | {x['route']} | {x['calls']} | {x['citation'].replace('https://', '')[:60]} | "
            f"{x['body'][:140].replace('|', '/').replace(chr(10), ' ')}... |"
        )
    miss = [x for x in L if "route" not in x]
    if miss:
        out += ["", "Not completed (Groq rate limit, retry when the quota resets): " + "; ".join(f"“{x['question']}”" for x in miss) + "."]
    out += [
        "",
        "Caveat: the keyword check is lenient. For example, “What is expense ratio?” was answered correctly but cited a broader "
        "Kotak page rather than a dedicated expense-ratio page. Four factual answers and four guard answers are a small sample, "
        "not a statistically meaningful accuracy figure.",
    ]
out += ["", evals]
(ROOT / "Docs/evals-report.md").write_text("\n".join(out), encoding="utf-8")
print(f"hit@5 {hits}/{n}  hit@1 {hit1}  mrr {mrr / n:.3f}")
