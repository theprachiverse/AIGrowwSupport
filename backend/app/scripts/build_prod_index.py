"""Build the production retrieval bundle from the full local index (`data/index`).

    cd backend && uv run python -m app.scripts.build_prod_index [--out ../data/prod_index] [--max-tier 1]

Why a separate bundle: the answer agent only ever sees tier-1 (official) chunks, so the deployed image does not need the
tier-2/3 Groww blog and scheme pages that make up more than half of `data/index`. The bundle is one `.npy` (float16
vectors, L2-normalised) plus one gzipped `.meta.jsonl.gz`, about a quarter of the size, loads faster, and needs less RAM.

Every row also carries `as_of`, the day its source was indexed. The answer footer ("Last updated from sources: ...")
uses it; without it the date would be the file's modification time, which becomes the deploy date after a copy.
"""

import argparse
import glob
import gzip
import json
from datetime import datetime
from pathlib import Path

import numpy as np

from app.retrieval.search import INDEX_DIR, OFFTOPIC


def _fetch_dates(corpus_file: Path) -> dict[str, str]:
    """url -> the day the page was last fetched or re-verified, from the corpus file. The file time of an index is the day it
    was REBUILT, which would claim a page is fresh when it was only re-embedded."""
    out: dict[str, str] = {}
    if corpus_file.exists():
        with open(corpus_file, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    d = json.loads(line)
                    if d.get("url") and d.get("fetched_at"):
                        out[d["url"]] = str(d["fetched_at"])[:10]
    return out


def build(src: Path, out: Path, max_tier: int) -> dict[str, int]:
    out.mkdir(parents=True, exist_ok=True)
    vectors: list[np.ndarray] = []
    kept_rows: list[dict] = []
    sources: set[str] = set()
    for npy in sorted(glob.glob(str(src / "*.npy"))):
        stamp = datetime.fromtimestamp(Path(npy).stat().st_mtime).date().isoformat()
        fetched = _fetch_dates(src.parent / "corpus" / (Path(npy).stem + ".jsonl"))
        with open(npy[:-4] + ".meta.jsonl", encoding="utf-8") as f:
            rows = [json.loads(line) for line in f if line.strip()]
        vecs = np.load(npy)
        if len(rows) != len(vecs):
            raise SystemExit(f"{npy}: {len(vecs)} vectors but {len(rows)} metadata rows; rebuild the index")
        keep = [
            i
            for i, m in enumerate(rows)
            if m["tier"] <= max_tier and not (m["source"] in ("sebi", "amfi") and OFFTOPIC.search(m["title"]))
        ]
        if keep:
            sources.add(Path(npy).stem)
        vectors.append(vecs[keep].astype(np.float16))
        kept_rows += [{**rows[i], "as_of": fetched.get(rows[i]["url"], stamp)} for i in keep]
    if not kept_rows:
        raise SystemExit("nothing to bundle: no rows at or below the requested tier")
    np.save(out / "index.npy", np.vstack(vectors))
    with gzip.open(out / "index.meta.jsonl.gz", "wt", encoding="utf-8", compresslevel=9) as f:
        for m in kept_rows:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")
    return {"chunks": len(kept_rows), "sources": len(sources)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(INDEX_DIR))
    ap.add_argument("--out", default=str(INDEX_DIR.parent / "prod_index"))
    ap.add_argument("--max-tier", type=int, default=1)
    a = ap.parse_args()
    stats = build(Path(a.src), Path(a.out), a.max_tier)
    out = Path(a.out)
    mb = sum(p.stat().st_size for p in out.iterdir()) / 1e6
    print(f"bundle: {stats['chunks']} chunks from {stats['sources']} sources -> {out} ({mb:.0f} MB)")


if __name__ == "__main__":
    main()
