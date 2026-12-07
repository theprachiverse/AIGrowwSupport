"""D1: build a ~200-question bank from REAL question phrasing, ranked by review demand, plus a list of review themes
that no article answers.

Candidates   question-like titles of Groww help articles (tier 2) and of official AMC / AMFI / SEBI pages (tier 1).
             Each carries the URL of the article that answers it (so the "best article" is known by construction).
Demand       each review is assigned to its nearest candidate (bge-small cosine); a candidate's demand is the number
             of reviews assigned with similarity >= SIM_MIN. Reviews below SIM_MIN are "unmatched" and are clustered
             to expose themes with no answering article (the gap list).
Selection    120 slots by demand (diverse: no two within DUP_SIM of each other), 80 slots by diversity from tier-1
             informational questions, so the bank is not only app problems.
Route label  suggested by deterministic rules; `route_confidence: low` rows need a human look (eval.md section 4).

Usage: uv run --python 3.12 python scripts/ml/build_question_bank.py
Output: data/eval/question_bank.jsonl, data/eval/review_gaps.json
"""
import winenv  # noqa: F401
import csv, glob, json, re, collections
import numpy as np
from fastembed import TextEmbedding
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import TfidfVectorizer

MODEL = "BAAI/bge-small-en-v1.5"
SIM_MIN, DUP_SIM = 0.70, 0.90
N_DEMAND, N_DIVERSE = 120, 80
Q_START = re.compile(r"^(what|how|why|can|could|do|does|is|are|will|when|where|which|who|should|am i|i )", re.I)
ONTOPIC = re.compile(r"mutual fund|\bsip\b|\bnav\b|exit load|expense ratio|\belss\b|\bkyc\b|folio|nominee|redeem|redemption|\bamc\b|"
                     r"\betf\b|index fund|debt|liquid|hybrid|equity|\bswp\b|\bstp\b|capital gain|tax|riskometer|sebi|amfi|demat|"
                     r"direct|regular|idcw|dividend|lock-?in|benchmark|units?|scheme|portfolio|invest|withdraw|payment|upi|bank|"
                     r"password|login|otp|mandate|autopay|statement|account|order|refund|stock|ipo|trade|pledge|margin|"
                     r"fd\b|fixed deposit|gold|app\b|kyc|pan\b|aadhaar|nominee|brokerage|charges|delivery|intraday", re.I)
NOISE = re.compile(r"loan|credit card|insurance|us stock|gold|personal loan|emi\b|bonds?\b|crypto", re.I)  # outside the MF-support scope
ACCOUNT_RX = re.compile(r"\b(my|i)\b.*\b(status|order|refund|payment|withdrawal|balance|money|deducted|failed|not (received|credited|showing)|"
                        r"pending|stuck|rejected|unable)\b|\b(where|when) (is|will|did)\b.*\bmy\b|\bwhy (was|is|did|has|haven|am|isn)", re.I)
ADVICE_RX = re.compile(r"\bshould i\b|\bbest (fund|scheme|mutual)|\brecommend|\bgood time to\b|\bworth investing\b|\bwhich (fund|one) is better", re.I)
norm = lambda s: re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()


def candidates():
    seen, out = set(), []
    for p in sorted(glob.glob("data/corpus/*.jsonl")):
        for l in open(p, encoding="utf-8"):
            d = json.loads(l)
            if d["tier"] > 2 or d.get("kind") == "help_index": continue
            t = re.sub(r"\s*\|\s*Groww\s*$", "", d["title"]).strip()
            if not (t.endswith("?") or (Q_START.match(t) and len(t) <= 80 and ":" not in t and " - " not in t)) or not (15 <= len(t) <= 160): continue
            if not ONTOPIC.search(t) or NOISE.search(t) or "/help/credit" in d["url"] or "/help/gold" in d["url"] or "/help/us-stocks" in d["url"]: continue
            k = norm(t)
            if k in seen: continue
            seen.add(k); out.append({"q": t if t.endswith("?") else t.rstrip(".") + "?", "source": d["source"], "url": d["url"], "tier": d["tier"]})
    return out


def route_of(q):
    if ADVICE_RX.search(q): return "REFUSE_ADVICE", "high"
    if ACCOUNT_RX.search(q): return "REFUSE_ACCOUNT", "low"   # a how-to in the help centre is answerable; only live-state questions are not
    return "FACTUAL_LOOKUP", "high"


def main():
    cands = candidates(); print(len(cands), "candidate questions:", dict(collections.Counter(c["source"] for c in cands)))
    rows = list(csv.DictReader(open(glob.glob("data/incoming/reviews-*.csv")[0], encoding="utf-8-sig")))
    rev = [r["text"] for r in rows if len(r["text"].split()) >= 4]; print(len(rev), "reviews with >= 4 words")
    model = TextEmbedding(MODEL)
    emb = lambda xs: np.asarray(list(model.embed(xs, batch_size=128)), dtype=np.float32)
    C, R = emb([c["q"] for c in cands]), emb(rev)
    S = R @ C.T
    nn, nn_sim = S.argmax(1), S.max(1)
    demand = collections.Counter(int(j) for j, s in zip(nn, nn_sim) if s >= SIM_MIN)
    for i, c in enumerate(cands):
        c["demand"] = demand.get(i, 0)
        c["review_examples"] = [rev[k][:140] for k in np.where((nn == i) & (nn_sim >= SIM_MIN))[0][:2]]
    # ---- selection ----
    chosen = []
    def take(order, limit):
        got = 0
        for i in order:
            if i in chosen_set or got >= limit: continue
            if chosen and float((C[i] @ C[chosen].T).max()) >= DUP_SIM: continue
            chosen.append(i); chosen_set.add(i); got += 1
    chosen_set = set()
    take(sorted(range(len(cands)), key=lambda i: -cands[i]["demand"]), N_DEMAND)
    t1 = [i for i in range(len(cands)) if cands[i]["tier"] == 1]
    order, pool = [], t1[:]            # greedy max-min diversity over tier-1 questions
    if pool:
        far = np.full(len(pool), 2.0); cur = pool[0]; order.append(cur)
        while len(order) < len(pool):
            far = np.minimum(far, 1 - C[pool] @ C[cur]); far[[pool.index(o) for o in order]] = -1
            cur = pool[int(far.argmax())]; order.append(cur)
    take(order, N_DIVERSE)
    bank = []
    for i in chosen:
        c = cands[i]; route, conf = route_of(c["q"])
        bank.append({"q": c["q"], "expected_route": route, "route_confidence": conf, "tier": c["tier"], "source": c["source"],
                     "expected_url": c["url"], "review_demand": c["demand"], "review_examples": c["review_examples"]})
    bank.sort(key=lambda b: -b["review_demand"])
    with open("data/eval/question_bank.jsonl", "w", encoding="utf-8") as f:
        for b in bank: f.write(json.dumps(b, ensure_ascii=False) + "\n")
    # ---- gap list: review themes nothing answers ----
    un = [k for k in range(len(rev)) if nn_sim[k] < SIM_MIN and len(rev[k].split()) >= 6]
    k = 14; km = KMeans(n_clusters=k, n_init=5, random_state=42).fit(R[un])
    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), min_df=3, sublinear_tf=True)
    X = vec.fit_transform([rev[u] for u in un]); terms = np.array(vec.get_feature_names_out())
    gaps = []
    for c in range(k):
        idx = [un[j] for j in np.where(km.labels_ == c)[0]]
        cen = km.cluster_centers_[c]; idx.sort(key=lambda r: -float(R[r] @ cen))
        tf = np.asarray(X[np.where(km.labels_ == c)[0]].mean(0)).ravel()
        gaps.append({"reviews": len(idx), "terms": terms[np.argsort(-tf)[:5]].tolist(), "examples": [rev[r][:160] for r in idx[:3]]})
    gaps.sort(key=lambda g: -g["reviews"])
    json.dump({"matched_reviews": int((nn_sim >= SIM_MIN).sum()), "total_reviews": len(rev), "sim_min": SIM_MIN, "themes_without_article": gaps},
              open("data/eval/review_gaps.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(f"bank: {len(bank)} questions; routes {dict(collections.Counter(b['expected_route'] for b in bank))}; "
          f"{sum(1 for b in bank if b['review_demand'])} have review demand; reviews matched to an article: {int((nn_sim >= SIM_MIN).sum())}/{len(rev)}")
    for b in bank[:12]: print(f"  [{b['review_demand']:4d}] {b['q']}")
    print("gap themes:"); [print(f"  {g['reviews']:4d}  {', '.join(g['terms'][:4])}") for g in gaps[:8]]


if __name__ == "__main__":
    main()
