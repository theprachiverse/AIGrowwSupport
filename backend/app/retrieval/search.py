"""Hybrid retrieval: BM25 + dense (bge-small) fused with reciprocal-rank fusion, then cross-encoder rerank.

Two back-ends behind one `Hit` type:
 - `LocalIndex`: the numpy index built by `scripts/ml/build_index.py` (data/index/*.npy + *.meta.jsonl). This is what
   runs today and what the 94% retrieval eval measures.
 - `hybrid_search_pg`: the pgvector + full-text SQL from impl 7. Not yet run against a real PostgreSQL.

Only chunks with tier <= max_tier are searchable; tier 3 and synthetic text are never citable (corpus tier rule).
"""

import glob
import gzip
import json
import re
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np

from app.privacy.detectors import find_pii
from app.privacy.normalize import normalize
from app.settings import settings

from . import embed
from .bm25 import SparseBM25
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
# Cross-encoder budget, the dominant query cost on CPU. Swept on the 48-question tier-1 eval: 20 x 600 keeps MRR (0.825 vs
# 0.826 at 40 x 1200) and recall, at ~2.4x lower latency. Without the cross-encoder MRR is 0.78 (still 48/48 lenient recall).
RERANK_CANDIDATES, RERANK_CHARS = 20, 600
QUERY_CACHE_SIZE = 256


def safe_title(title: str) -> str:
    """Corpus titles are sometimes raw file names ("factsheetmay2220220531 070541", a 32-hex id): long digit runs the PII
    firewall would flag in every prompt and database column that carries the title. Public identifiers, not personal
    data, so drop the digit runs instead of withholding the document."""
    if not find_pii(normalize(title)):
        return title
    cleaned = re.sub(r"\s+", " ", re.sub(r"\d{4,}", "", title)).strip()
    if find_pii(normalize(cleaned)):
        cleaned = re.sub(r"\s+", " ", re.sub(r"\d+", "", cleaned)).strip()
    return cleaned or "Untitled document"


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


def _read_meta(npy: str) -> list[dict[str, Any]]:
    """`<name>.meta.jsonl`, or the gzipped form the production bundle uses."""
    base = npy[:-4] + ".meta.jsonl"
    opener, path = (gzip.open, base + ".gz") if Path(base + ".gz").exists() else (open, base)
    with opener(path, "rt", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


class LocalIndex:
    def __init__(self, max_tier: int = 2, index_dir: Path | str | None = None) -> None:
        d = Path(index_dir or INDEX_DIR)
        vecs, self.meta = [], []
        self.source_dates: dict[str, date] = {}  # fallback only: rows of a production bundle carry their own `as_of`
        for npy in sorted(glob.glob(str(d / "*.npy"))):
            self.source_dates[Path(npy).stem] = datetime.fromtimestamp(Path(npy).stat().st_mtime).date()
            rows = _read_meta(npy)
            v = np.load(npy)
            keep = [
                i
                for i, m in enumerate(rows)
                if m["tier"] <= max_tier and not (m["source"] in ("sebi", "amfi") and OFFTOPIC.search(m["title"]))
            ]
            vecs.append(v[keep])  # kept as stored (float16 in bundles): half the RAM of float32, see _dense()
            self.meta += [rows[i] for i in keep]
            del rows, v
        if not self.meta:
            raise FileNotFoundError(f"no index found in {d}; build it with scripts/ml/build_index.py")
        self.vecs = vecs[0] if len(vecs) == 1 else np.vstack(vecs)
        self.bm25 = SparseBM25(_tok(m["title"] + " " + m["text"]) for m in self.meta)

    def _dense(self, qv: np.ndarray) -> np.ndarray:
        """Cosine scores against every chunk. Vectors may be float16 (half the memory); multiply in float32 blocks so the
        sums keep full precision and the temporary copy stays small."""
        if self.vecs.dtype == np.float32:
            return self.vecs @ qv
        out = np.empty(len(self.vecs), dtype=np.float32)
        for a in range(0, len(self.vecs), 8192):
            out[a : a + 8192] = self.vecs[a : a + 8192].astype(np.float32) @ qv
        return out

    def _hit(self, i: int, **scores: float) -> Hit:
        m = self.meta[i]
        return Hit(
            as_of=date.fromisoformat(m["as_of"]) if m.get("as_of") else self.source_dates.get(m["source"]),
            chunk_id=chunk_id(m["source"], m["url"].rsplit("/", 1)[-1] or m["title"], m["chunk"], m["text"]),
            url=m["url"], title=safe_title(m["title"]), text=m["text"], tier=m["tier"], kind=m["kind"], source=m["source"],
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
        cand: int = RERANK_CANDIDATES,
        rerank_chars: int = RERANK_CHARS,
        do_rerank: bool | None = None,
    ) -> list[Hit]:
        """Hybrid search. Results are cached per query (the agent repeats searches during repair turns).
        do_rerank=None follows settings.rerank (RERANK=off drops the cross-encoder: about 380 MB less RAM)."""
        do_rerank = settings.rerank if do_rerank is None else do_rerank
        key = (q, k, scheme, pool, rrf_k, cand, rerank_chars, do_rerank)
        cache = self.__dict__.setdefault("_cache", OrderedDict())
        if key in cache:
            cache.move_to_end(key)
            return list(cache[key])
        out = self._search(q, k, pool=pool, rrf_k=rrf_k, cand=cand, rerank_chars=rerank_chars, do_rerank=do_rerank)
        cache[key] = out
        if len(cache) > QUERY_CACHE_SIZE:
            cache.popitem(last=False)
        return list(out)

    def _search(
        self, q: str, k: int, *, pool: int, rrf_k: int, cand: int, rerank_chars: int, do_rerank: bool
    ) -> list[Hit]:
        qv = np.asarray(embed.embed_query(q), dtype=np.float32)
        dense = self._dense(qv)  # both L2-normalised -> cosine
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
