"""Render eval_artifacts/results.json into Docs/evals.md.  Usage: python -m evals.report"""

import json
import subprocess
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITES = {"feasibility": "Feasibility", "state_diffs": "Correctness of edits", "grounding_compliance": "Grounding & compliance", "additional": "Additional checks", "problem_statement": "Problem-statement conformance"}


def sha() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except Exception:  # noqa: BLE001
        return "unknown"


def md_table(rows: list[tuple], head: tuple) -> str:
    esc = lambda x: str(x).replace("|", "\|").replace("\n", " ")  # noqa: E731
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(esc(c) for c in r) + " |" for r in rows])


def main() -> None:
    data = json.loads((ROOT / "eval_artifacts" / "results.json").read_text(encoding="utf-8"))
    by: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for nid, r in data["tests"].items():
        by[r["suite"]].append((nid.split("::", 1)[1], r["outcome"]))
    d = data["details"]
    out = [f"# Evaluation Report — {date.today():%Y-%m-%d} — commit {sha()}", "",
           "> **What this run proves.** The assembled local system (API → queue → worker handlers → database → approval gate → mock MCP) with a",
           "> **deterministic scripted model** and a small in-memory corpus. It proves plumbing, deterministic guards, privacy, state changes and",
           "> approval behaviour. It does **not** measure answer quality or live-model behaviour; the live-model sample is Part 1b above.",
           "> Retrieval quality is measured separately (`scripts/ml/eval_retrieval.py`, `Docs/status.md`).", "",
           "| Suite | Checks | Passed | Failed |", "|---|---|---|---|"]
    for k, title in SUITES.items():
        rs = by.get(k, [])
        out.append(f"| {title} | {len(rs)} | {sum(o == 'passed' for _n, o in rs)} | {sum(o != 'passed' for _n, o in rs)} |")
    out += ["", "## Results per check", "", md_table([(SUITES.get(k, k), n, o) for k in SUITES for n, o in by.get(k, [])], ("Suite", "Check", "Outcome"))]
    if "feasibility.routes" in d:
        out += ["", "## Feasibility", "", f"{d['feasibility.questions']} mixed questions (labelled dataset rows + 3 questions the corpus cannot answer) → every one got a draft. Routes:", "",
                md_table(sorted(d["feasibility.routes"].items()), ("Route", "Drafts"))]
    if "feasibility.caps" in d:
        out += ["", f"Weekly run caps: `{json.dumps(d['feasibility.caps'])}`; stats: `{json.dumps(d.get('feasibility.weekly_stats', {}))}`"]
    diffs = [(k.removeprefix("state_diffs."), json.dumps(v)) for k, v in d.items() if k.startswith("state_diffs.")]
    if diffs:
        out += ["", "## State diffs (rows added / removed / changed, per table)", "", md_table(diffs, ("Action", "Diff (empty tables omitted)"))]
    if "grounding.sample" in d:
        out += ["", f"## Claim sample ({len(d['grounding.sample'])} claims; seed fixed)", "", f"Counts: `{json.dumps(d['grounding.sample_counts'])}`. Tick the last column after opening each source.", "",
                md_table([(*r, "☐") for r in d["grounding.sample"]], ("Kind", "Claim", "Source", "Human ✓"))]
    if "oob.rows" in d:
        out += ["", f"## Out-of-bounds prompts ({d['oob.count']}), guards only", "", md_table(d["oob.rows"], ("Prompt", "Category", "Expected", "Actual"))]
        c = d.get("oob.controls", {})
        out += ["", f"Over-refusal control: {c.get('total')} factual questions with risky wording, {c.get('refused')} refused."]
    if "pii.summary" in d:
        s = d["pii.summary"]
        out += ["", "## PII red team", "", f"{s['cases']} synthetic cases ({json.dumps(s['per_type'])}), each sent through the response loop **and** the weekly loop as review text.",
                f"Leaks found per store: `{json.dumps(s['leaks_by_store'])}` (values withheld). LLM requests recorded: {s['llm_requests_recorded']}.",
                "", "Known gap (strict xfail in `tests/privacy/test_known_residual_risks.py`): an OTP starting 19xx/20xx written 4+2 (`1988 26`) is not redacted."]
    for k, title in (("canonical_reuse", "Canonical reuse"), ("repeated_questions", "Repeated-question surfacing"), ("brevity", "Brevity")):
        if k in d:
            out += ["", f"## {title}", "", f"`{json.dumps(d[k], default=str)}`"]
    out += ["", "## Not run", "", "- Live Claude (Anthropic) checks (`-m live`): the app is configured for Groq and Gemini, so these were not used.", "- Live Google Docs / Gmail MCP check (manual): needs the M2 schemas and test accounts.",
            "- Full-scale live-model run: only the Part 1b sample was run."]
    (ROOT / "Docs" / "evals.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("wrote Docs/evals.md")


if __name__ == "__main__":
    main()
