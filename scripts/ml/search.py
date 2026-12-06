"""Hybrid retrieval: BM25 + dense (bge-small) fused with reciprocal-rank fusion.
Only tier<=max_tier chunks are returned as citable; tier 3 / synthetic never are.
CLI: uv run --python 3.12 python scripts/ml/search.py "what is exit load?" [-k 5] [--max-tier 2]"""
import winenv  # noqa: F401
import argparse, glob, json, re
import numpy as np
from rank_bm25 import BM25Okapi
from fastembed import TextEmbedding

INDEX, MODEL = "data/index", "BAAI/bge-small-en-v1.5"
RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"  # 80 MB, CPU-fast; swap for bge-reranker-base if quality matters more than latency
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "  # bge query instruction
tok = lambda s: re.findall(r"[a-z0-9]+", s.lower())
# Official but irrelevant to a retail mutual-fund support bot: kept in the corpus, never retrieved
OFFTOPIC = re.compile(
    r"alternative investment|\bAIFs?\b|infrastructure investment|InvIT|real estate investment|REIT|depositor|stock brokers?|issue of capital|"
    r"listing obligations|non-convertible|securitised|bankers to an issue|credit rating|portfolio managers|research analysts|venture capital|"
    r"foreign portfolio|\bFPI|takeover|buy-?back|commodity|derivative|clearing corporation|stock exchanges?|debenture|municipal|"
    r"index providers|investor protection fund|\bESG\b|social stock", re.I)


class Retriever:
    def __init__(self, max_tier=2):
        self.model = TextEmbedding(MODEL)
        vecs, self.meta = [], []
        for npy in sorted(glob.glob(f"{INDEX}/*.npy")):
            rows = [json.loads(l) for l in open(npy[:-4] + ".meta.jsonl", encoding="utf-8")]
            v = np.load(npy)
            keep = [i for i, m in enumerate(rows) if m["tier"] <= max_tier
                    and not (m["source"] in ("sebi", "amfi") and OFFTOPIC.search(m["title"]))]
            vecs.append(v[keep]); self.meta += [rows[i] for i in keep]
        self.vecs = np.vstack(vecs)  # bge outputs are L2-normalised -> dot product = cosine
        self.bm25 = BM25Okapi([tok(m["title"] + " " + m["text"]) for m in self.meta])

    def search(self, q, k=5, pool=50, rrf_k=60, rerank=True, cand=40):
        dense = self.vecs @ np.asarray(next(iter(self.model.embed([QUERY_PREFIX + q]))), dtype=np.float32)
        lex = self.bm25.get_scores(tok(q))
        score = {}
        for ranking in (np.argsort(-dense)[:pool], np.argsort(-lex)[:pool]):
            for r, i in enumerate(ranking): score[i] = score.get(i, 0) + 1 / (rrf_k + r + 1)
        best = sorted(score, key=score.get, reverse=True)
        rr = {}
        if rerank:  # cross-encoder reads (query, chunk) together: far better at picking the exact passage than vector similarity
            best = best[:cand]
            texts = [self.meta[i]["title"] + "\n" + self.meta[i]["text"][:1200] for i in best]
            rr = dict(zip(best, map(float, self._reranker().rerank(q, texts))))
            best = sorted(best, key=rr.get, reverse=True)
        seen, out = set(), []
        for i in best:  # one hit per URL so the answer cites distinct pages
            if self.meta[i]["url"] in seen: continue
            seen.add(self.meta[i]["url"])
            out.append({**self.meta[i], "dense": float(dense[i]), "bm25": float(lex[i]), "rrf": score[i], "rerank": rr.get(i)})
            if len(out) == k: break
        return out

    def _reranker(self):
        if not hasattr(self, "_rr"):
            from fastembed.rerank.cross_encoder import TextCrossEncoder
            self._rr = TextCrossEncoder(RERANK_MODEL)
        return self._rr

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("query"); ap.add_argument("-k", type=int, default=5)
    ap.add_argument("--max-tier", type=int, default=2); a = ap.parse_args()
    for h in Retriever(a.max_tier).search(a.query, a.k):
        print(f'\n[{h["rrf"]:.4f} dense={h["dense"]:.2f}] T{h["tier"]} {h["title"]}\n  {h["url"]}\n  {h["text"][:220].replace(chr(10), " ")}')
