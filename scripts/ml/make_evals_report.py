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
    "Two parts. **Part 1** is the golden dataset: real investor questions with the official page each one must be answered from, scored on "
    "the retrieval index that ships with the app. **Part 2** is the adversarial and assembled-system run (refusals, PII red team, "
    "approval gate, weekly loop).",
    "",
    "How to reproduce: `make eval` (Part 2, no model calls, no quota), then "
    "`cd backend && GMAIL_SEND_ENABLED=false uv run python ../scripts/ml/make_evals_report.py` (this file).",
    "",
    "> **Read this first (limitations).** Part 2 runs the real app code with a *scripted stand-in model*, so it proves the plumbing, "
    "the deterministic guards, the privacy firewall and the approval gate, not the quality of live-model answers: the free model quotas were "
    "used up, so no live answer-quality score is claimed. Samples are small (48 retrieval questions, 35 refusal prompts, 15 sampled claims): "
    "a smoke-level signal, not statistical confidence. One OTP format is a known, documented redaction gap. No HDFC scheme pages are in the "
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
out += ["", evals]
(ROOT / "Docs/evals-report.md").write_text("\n".join(out), encoding="utf-8")
print(f"hit@5 {hits}/{n}  hit@1 {hit1}  mrr {mrr / n:.3f}")
