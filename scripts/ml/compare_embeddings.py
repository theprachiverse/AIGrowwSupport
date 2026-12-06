"""Compare embedding models on real Play Store reviews for the weekly pulse.
Usage: uv run --python 3.12 python scripts/ml/compare_embeddings.py [--weeks 2026-W47 2026-W48] [--csv path]

No hand labels exist yet, so quality is judged three ways:
  1. silhouette of KMeans (k=3..8) on that week's reviews  (cluster separation)
  2. ARI/NMI against weak keyword labels (a theme the review clearly names: login, withdrawal, KYC ...)
  3. seed stability: ARI between two KMeans runs with different seeds (a pulse must be repeatable)
plus embedding speed. Prints c-TF-IDF top terms for the winner's clusters so a human can eyeball them."""
import winenv  # noqa: F401
import argparse, csv, glob, re, time
import numpy as np
from fastembed import TextEmbedding
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.metrics import adjusted_rand_score, normalized_mutual_info_score, silhouette_score

MODELS = ["BAAI/bge-small-en-v1.5", "sentence-transformers/all-MiniLM-L6-v2",
          "BAAI/bge-base-en-v1.5", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"]

# weak labels: first matching rule wins; reviews matching none are excluded from ARI/NMI only
RULES = [("login_otp", r"\b(otp|login|log in|sign ?in|password|pin|biometric)\b"),
         ("withdraw_payment", r"\b(withdraw|withdrawal|payment|upi|bank|refund|deposit|add money|transaction|settle)\w*"),
         ("kyc_account", r"\b(kyc|verification|verify|account opening|aadhaar|pan|demat|document)\w*"),
         ("slow_crash", r"\b(slow|lag|laggy|hang|crash|bug|glitch|loading|error|not working|freez)\w*"),
         ("charges", r"\b(charge|charges|brokerage|fee|fees|hidden|dp charge|penalty)\w*"),
         ("support", r"\b(support|customer care|customer service|response|complaint|helpdesk|no reply)\w*"),
         ("ui_ux", r"\b(ui|interface|design|easy to use|user friendly|simple|clean|smooth)\b"),
         ("returns_mf", r"\b(mutual fund|sip|nav|returns|profit|loss|portfolio)\w*")]
RULES = [(n, re.compile(p, re.I)) for n, p in RULES]


def weak_label(t):
    for n, r in RULES:
        if r.search(t): return n
    return None


def top_terms(texts, labels, k, n=8):
    docs = [" ".join(t for t, l in zip(texts, labels) if l == c) for c in range(k)]
    cv = CountVectorizer(stop_words="english", min_df=1, ngram_range=(1, 2), max_features=20000)
    X = cv.fit_transform(docs).toarray().astype(float)
    tf = X / X.sum(1, keepdims=True)
    idf = np.log(1 + X.sum() / (X.sum(0) + 1))  # c-TF-IDF
    terms = np.array(cv.get_feature_names_out())
    return [", ".join(terms[np.argsort(-(tf[c] * idf))[:n]]) for c in range(k)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--weeks", nargs="*", default=["2026-W47", "2026-W48"])
    ap.add_argument("--csv", default=None)
    a = ap.parse_args()
    path = a.csv or sorted(glob.glob("data/incoming/reviews-*.csv"))[-1]
    rows = [r for r in csv.DictReader(open(path, encoding="utf-8")) if r["iso_week"] in a.weeks]
    texts = [r["text"] for r in rows if len(r["text"].split()) >= 4]  # short reviews stay in counts, out of clustering
    print(f"{path}\nweeks={a.weeks}  reviews={len(rows)}  clustered={len(texts)}")
    weak = [weak_label(t) for t in texts]
    idx = [i for i, w in enumerate(weak) if w]
    print(f"weak-labelled: {len(idx)} ({len(idx) / len(texts):.0%})  " +
          ", ".join(f"{n}={sum(1 for w in weak if w == n)}" for n, _ in RULES))
    results = {}
    for m in MODELS:
        try:
            model = TextEmbedding(m)
        except Exception as e:
            print(f"\n[{m}] unavailable: {str(e)[:100]}"); continue
        t = time.time()
        E = np.asarray(list(model.embed(texts, batch_size=64)), dtype=np.float32)
        E /= np.linalg.norm(E, axis=1, keepdims=True)
        sec = time.time() - t
        sil = {k: silhouette_score(E, KMeans(k, n_init=5, random_state=0).fit_predict(E)) for k in range(3, 9)}
        bestk = max(sil, key=sil.get)
        k5a = KMeans(5, n_init=5, random_state=0).fit_predict(E)
        k5b = KMeans(5, n_init=5, random_state=1).fit_predict(E)
        yt = [weak[i] for i in idx]
        ari, nmi = adjusted_rand_score(yt, k5a[idx]), normalized_mutual_info_score(yt, k5a[idx])
        stab = adjusted_rand_score(k5a, k5b)
        results[m] = dict(dim=E.shape[1], sec=sec, rps=len(texts) / sec, sil5=sil[5], bestk=bestk, ari=ari, nmi=nmi, stab=stab, labels=k5a)
        print(f"\n[{m}] dim={E.shape[1]}  {sec:.0f}s ({len(texts) / sec:.0f} reviews/s)  silhouette k=5: {sil[5]:.3f}  best k={bestk} ({sil[bestk]:.3f})"
              f"\n    vs weak labels  ARI={ari:.3f}  NMI={nmi:.3f}   seed-stability ARI={stab:.3f}")
    if not results: return
    win = max(results, key=lambda m: results[m]["nmi"])
    print(f"\n=== top terms per cluster (k=5) for {win} (best NMI vs weak labels) ===")
    for c, terms in enumerate(top_terms(texts, results[win]["labels"], 5)):
        n = int((results[win]["labels"] == c).sum())
        print(f" cluster {c} (n={n}): {terms}")


if __name__ == "__main__":
    main()
