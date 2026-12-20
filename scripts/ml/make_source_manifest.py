"""Writes Docs/source-manifest.md: every official URL the answers can cite, read from the shipped retrieval index.

Run: uv run --project backend python scripts/ml/make_source_manifest.py
"""

import collections
import gzip
import json
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parents[2]
PUBLISHER = {
    "amfi": "AMFI (Association of Mutual Funds in India)",
    "sebi": "SEBI (Securities and Exchange Board of India)",
    "investorsebi": "SEBI Investor portal",
    "mfsahihai": "AMFI Mutual Funds Sahi Hai investor awareness",
    "uti": "UTI Mutual Fund (AMC)",
    "kotak": "Kotak Mahindra Mutual Fund (AMC)",
    "sbimf": "SBI Mutual Fund (AMC)",
    "invesco": "Invesco Mutual Fund (AMC)",
    "growwmf": "Groww Mutual Fund (AMC)",
    "groww-curated": "Groww (curated pages)",
}

rows = [json.loads(line) for line in gzip.open(ROOT / "data/prod_index/index.meta.jsonl.gz", "rt", encoding="utf-8")]
by: dict[str, dict[str, str]] = collections.defaultdict(dict)
chunks: collections.Counter[str] = collections.Counter()
for r in rows:
    by[r["source"]].setdefault(r["url"], (r.get("title") or "").strip())
    chunks[r["source"]] += 1
total = sum(len(v) for v in by.values())
as_of = max(r.get("as_of") or "" for r in rows)

out = [
    "# Source manifest",
    "",
    f"Every official page the system can cite: **{total} URLs** from **{len(by)} publishers**, "
    f"{len(rows):,} searchable passages, captured up to {as_of}. This list is generated from the retrieval index that ships with the app "
    "(`data/prod_index/`), so it is exactly what an answer can link to. A draft carries one of these URLs and nothing else.",
    "",
    "Regenerate: `uv run --project backend python scripts/ml/make_source_manifest.py`.",
    "",
    "**Rules.** Official sources only (regulator, the fund house itself, or Groww). Public pages only, collected within each site's robots.txt. "
    "Blogs and third-party sites are not in this index. No personal data is stored.",
    "",
    "## Summary",
    "",
    "| Publisher | Domain | URLs | Passages |",
    "|---|---|---|---|",
]
for k, urls in sorted(by.items(), key=lambda x: -len(x[1])):
    hosts = collections.Counter(urlparse(u).netloc for u in urls).most_common(1)[0][0]
    out.append(f"| {PUBLISHER.get(k, k)} | {hosts} | {len(urls)} | {chunks[k]:,} |")
out.append(f"| **Total** | | **{total}** | **{len(rows):,}** |")
out.append("")
for k, urls in sorted(by.items(), key=lambda x: -len(x[1])):
    out += [f"## {PUBLISHER.get(k, k)} ({len(urls)})", ""]
    for u, t in sorted(urls.items()):
        label = unquote(u.rsplit('/', 1)[-1]) if u.lower().endswith('.pdf') else (t or u)
        out.append(f"- [{label.replace('[', '(').replace(']', ')')[:90]}]({u})")
    out.append("")
(ROOT / "Docs/source-manifest.md").write_text("\n".join(out), encoding="utf-8")
print(total, "urls written")
