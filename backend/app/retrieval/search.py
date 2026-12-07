"""Hybrid retrieval: BM25 + dense (bge-small) fused with reciprocal-rank fusion, then cross-encoder rerank.

Two back-ends behind one `Hit` type:
 - `LocalIndex`: the numpy index built by `scripts/ml/build_index.py` (data/index/*.npy + *.meta.jsonl). This is what
   runs today and what the 94% retrieval eval measures.
 - `hybrid_search_pg`: the pgvector + full-text SQL from impl 7. Not yet run against a real PostgreSQL.

Only chunks with tier <= max_tier are searchable; tier 3 and synthetic text are never citable (corpus tier rule).
"""

import glob
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
from rank_bm25 import BM25Okapi

from . import embed
from .chunk import chunk_id

INDEX_DIR = Path(__file__).resolve().parents[3] / "data" / "index"
_tok = lambda s: re.findall(r"[a-z0-9]+", s.lower())  # noqa: E731

# Official but irrelevant to a retail mutual-fund support bot: kept in the corpus, never retrieved.
OFFTOPIC = re.compile(
    r"alternative investment|\bAIFs?\b|infrastructure investment|InvIT|real estate investment|REIT|depositor|"
    r"stock brokers?|issue of capital|listing obligations|non-convertible|securitised|bankers to an issue|"
    r"credit rating|portfolio managers|research analysts|venture capital|foreign portfolio|\bFPI|takeover|"
    r"buy-?back|commodity|derivative|clearing corporation|stock exchanges?|debenture|municipal|index providers|"
    r"investor protection fund|\bESG\b|social stock",
    re.I,
)

# D4: long scheme documents (KIM/SID/annual reports, `kind=pdf`) outrank short authoritative pages for general
# questions. Unless the query asks for such a document, they get a small penalty after the cross-encoder.
DOC_INTENT = re.compile(
    r"\b(kim|sid|sai|key information|scheme information|factsheet|fact sheet|annual report|circular|"
    r"master circular|regulations?|gazette|notification|addendum|portfolio disclosure|financial statements?)\b",
    re.I,
)
PDF_PENALTY = 2.5


@dataclass
class Hit:
    chunk_id: str
    url: str
    title: str
    text: str
    tier: int
    kind: str
    source: str
    section: str | None = None
    page: int | None = None
    as_of: date | None = None
    scores: dict[str, float] = field(default_factory=dict)

    @property
    def citable(self) -> bool:
        return self.tier <= 2  # whether the URL may be cited still needs Allowlist.is_allowed()


class LocalIndex:
    def __init__(self, max_tier: int = 2, index_dir: Path | str | None = None) -> None:
        d = Path(index_dir or INDEX_DIR)
        vecs, self.meta = [], []
        self.source_dates: dict[str, date] = {}
        for npy in sorted(glob.glob(str(d / "*.npy"))):
            self.source_dates[Path(npy).stem] = datetime.fromtimestamp(Path(npy).stat().st_mtime).date()
            rows = [json.loads(line) for line in open(npy[:-4] + ".meta.jsonl", encoding="utf-8")]
            v = np.load(npy)
            keep = [
                i
                for i, m in enumerate(rows)
                if m["tier"] <= max_tier and not (m["source"] in ("sebi", "amfi") and OFFTOPIC.search(m["title"]))
            ]
            vecs.append(v[keep])
            self.meta += [rows[i] for i in keep]
        if not self.meta:
            raise FileNotFoundError(f"no index found in {d}; build it with scripts/ml/build_index.py")
        self.vecs = np.vstack(vecs)
        self.bm25 = BM25Okapi([_tok(m["title"] + " " + m["text"]) for m in self.meta])

    def _hit(self, i: int, **scores: float) -> Hit:
        m = self.meta[i]
        return Hit(
            as_of=self.source_dates.get(m["source"]),
            chunk_id=chunk_id(m["source"], m["url"].rsplit("/", 1)[-1] or m["title"], m["chunk"], m["text"]),
            url=m["url"], title=m["title"], text=m["text"], tier=m["tier"], kind=m["kind"], source=m["source"],
            scores=scores,
        )  # fmt: skip

    def _ids(self) -> dict[str, int]:
        if not hasattr(self, "_by_id"):
            self._by_id = {self._hit(i).chunk_id: i for i in range(len(self.meta))}
        return self._by_id

    def get(self, cid: str) -> Hit | None:
        i = self._ids().get(cid)
        return None if i is None else self._hit(i)

    def neighbours(self, cid: str, n: int = 1) -> list[Hit]:
        """Chunks of the same document immediately before/after `cid` (same url, adjacent chunk numbers)."""
        i = self._ids().get(cid)
        if i is None:
            return []
        m = self.meta[i]
        out = []
        for j in range(max(0, i - n), min(len(self.meta), i + n + 1)):
            if j != i and self.meta[j]["url"] == m["url"]:
                out.append(self._hit(j))
        return out

    def search(
        self,
        q: str,
        k: int = 5,
        *,
        scheme: str | None = None,
        pool: int = 50,
        rrf_k: int = 60,
        cand: int = 40,
        do_rerank: bool = True,
    ) -> list[Hit]:
        qv = np.asarray(embed.embed_query(q), dtype=np.float32)
        dense = self.vecs @ qv  # both L2-normalised -> cosine
        lex = self.bm25.get_scores(_tok(q))
        fused: dict[int, float] = {}
        for ranking in (np.argsort(-dense)[:pool], np.argsort(-lex)[:pool]):
            for r, i in enumerate(ranking):
                fused[int(i)] = fused.get(int(i), 0.0) + 1 / (rrf_k + r + 1)
        best = sorted(fused, key=lambda i: fused[i], reverse=True)
        rr: dict[int, float] = {}
        if do_rerank:
            best = best[:cand]
            texts = [self.meta[i]["title"] + "\n" + self.meta[i]["text"][:1200] for i in best]
            rr = dict(zip(best, embed.rerank(q, texts), strict=True))
            penalise = not DOC_INTENT.search(q)
            final = {i: rr[i] - (PDF_PENALTY if penalise and self.meta[i]["kind"] == "pdf" else 0.0) for i in best}
            best = sorted(best, key=lambda i: final[i], reverse=True)
        seen: set[str] = set()
        out: list[Hit] = []
        for i in best:  # one hit per URL so an answer cites distinct pages
            if self.meta[i]["url"] in seen:
                continue
            seen.add(self.meta[i]["url"])
            sc = {"dense": float(dense[i]), "bm25": float(lex[i]), "rrf": fused[i]}
            if i in rr:
                sc["rerank"] = rr[i]
            out.append(self._hit(i, **sc))
            if len(out) == k:
                break
        return out


# ---------- PostgreSQL / pgvector path (impl 7). UNVERIFIED against a live database. ----------
HYBRID_SQL = """
WITH v AS (
  SELECT id, ROW_NUMBER() OVER (ORDER BY embedding <=> CAST(:qvec AS vector)) AS r
  FROM chunks
  WHERE active AND (CAST(:scheme AS text) IS NULL OR scheme = :scheme)
  ORDER BY embedding <=> CAST(:qvec AS vector) LIMIT 20
), k AS (
  SELECT c.id, ROW_NUMBER() OVER (ORDER BY ts_rank_cd(c.tsv, q) DESC) AS r
  FROM chunks c, websearch_to_tsquery('english', :qtext) q
  WHERE c.active AND c.tsv @@ q AND (CAST(:scheme AS text) IS NULL OR c.scheme = :scheme)
  ORDER BY ts_rank_cd(c.tsv, q) DESC LIMIT 20
)
SELECT c.id, c.source_id, c.section, c.page, c.text, c.volatile, c.as_of,
       s.title, s.url, s.last_checked_at,
       SUM(1.0 / (60 + u.r)) AS score
FROM (SELECT * FROM v UNION ALL SELECT * FROM k) u
JOIN chunks c ON c.id = u.id JOIN sources s ON s.id = c.source_id
GROUP BY c.id, s.id
ORDER BY score DESC
LIMIT :k
"""


def hybrid_search_pg(session: Any, q: str, *, k: int = 5, scheme: str | None = None) -> list[dict[str, Any]]:
    from sqlalchemy import text

    vec = "[" + ",".join(f"{x:.6f}" for x in embed.embed_query(q)) + "]"
    rows = session.execute(text(HYBRID_SQL), {"qvec": vec, "qtext": q, "scheme": scheme, "k": k}).mappings().all()
    return [dict(r) for r in rows]


def _vector(self: "LocalIndex", cid: str) -> list[float]:
    return [float(x) for x in self.vecs[self._ids()[cid]]]


LocalIndex.vector = _vector  # type: ignore[attr-defined]
