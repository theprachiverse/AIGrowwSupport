"""Mine realistic investor questions from the (non-citable) Groww blog + glossary/calculator FAQ text.
Questions only: the answers/sources stay official-only. Output feeds the eval set and the question classifier.
Usage: uv run --python 3.12 python scripts/ml/mine_questions.py [--clusters 80]"""
import argparse, json, re, collections
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.cluster import KMeans

SOURCES = ["groww-blog", "groww-glossary", "groww-calculators"]
START = r"(what|how|why|when|where|which|who|can|could|should|is|are|does|do|will|am i|can i|is it|are there)"
Q_LINE = re.compile(rf"^\W*(?:\d+[.)]\s*|q[.:]?\s*)?({START}\b[^?\n]{{12,150}}\?)\s*$", re.I)
TOPIC = re.compile(r"mutual fund|\bsip\b|\bnav\b|exit load|expense ratio|\belss\b|\bkyc\b|folio|nominee|redemption|redeem|\bamc\b|\betf\b|index fund|"
                   r"debt fund|liquid fund|hybrid|equity fund|\bswp\b|\bstp\b|lump ?sum|capital gain|\btax|riskometer|\bsebi\b|\bamfi\b|demat|"
                   r"direct plan|regular plan|dividend|idcw|\bxirr\b|\bcagr\b|\baum\b|lock-?in|benchmark|\bunits?\b|scheme|portfolio|invest", re.I)
NOISE = re.compile(r"\b(share price|stock price|ipo gmp|today'?s|live|target price|bitcoin|crypto|nifty today|sensex today|horoscope|bonus share|"
                   r"fixed deposit rate|fd rate|gold rate|petrol|salary|loan emi|credit card|insurance premium)\b", re.I)
PII = re.compile(r"[A-Z]{5}\d{4}[A-Z]|\b\d{10}\b|@")
norm = lambda s: re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--clusters", type=int, default=80); a = ap.parse_args()
    found, seen = [], set()
    for s in SOURCES:
        for line in open(f"data/corpus/{s}.jsonl", encoding="utf-8"):
            d = json.loads(line)
            for ln in d["text"].split("\n"):
                m = Q_LINE.match(ln.strip().lstrip("#-•* ").strip())
                if not m: continue
                q = re.sub(r"\s+", " ", m.group(1)).strip()
                if not TOPIC.search(q) or NOISE.search(q) or PII.search(q) or len(q.split()) < 4: continue
                k = norm(q)
                if k in seen: continue
                seen.add(k); found.append({"q": q, "source": s, "url": d["url"]})
    print(f"mined {len(found)} unique on-topic questions "
          f"({collections.Counter(f['source'] for f in found)})")
    # group near-duplicates/paraphrases; pick the member closest to each centroid as the representative
    vec = TfidfVectorizer(ngram_range=(1, 2), min_df=2, stop_words="english", sublinear_tf=True)
    X = vec.fit_transform([f["q"] for f in found])
    k = min(a.clusters, X.shape[0] // 3)
    km = KMeans(n_clusters=k, n_init=5, random_state=42).fit(X)
    sizes = collections.Counter(km.labels_)
    dist = km.transform(X)
    terms = np.array(vec.get_feature_names_out())
    reps = []
    for c in range(k):
        idx = np.where(km.labels_ == c)[0]
        best = idx[np.argmin(dist[idx, c])]
        top_terms = terms[np.argsort(-km.cluster_centers_[c])[:4]].tolist()
        reps.append({**found[best], "cluster": c, "cluster_size": int(sizes[c]), "topic_terms": top_terms})
    reps.sort(key=lambda r: -r["cluster_size"])
    with open("data/eval/mined_questions.jsonl", "w", encoding="utf-8") as f:
        for r in reps: f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open("data/eval/mined_all.jsonl", "w", encoding="utf-8") as f:
        for q, l in zip(found, km.labels_): f.write(json.dumps({**q, "cluster": int(l)}, ensure_ascii=False) + "\n")
    print(f"wrote {len(reps)} representative questions -> data/eval/mined_questions.jsonl (all {len(found)} -> mined_all.jsonl)")
    for r in reps[:25]: print(f"  [{r['cluster_size']:3d}] {r['q']}   <{', '.join(r['topic_terms'][:3])}>")

if __name__ == "__main__":
    main()
