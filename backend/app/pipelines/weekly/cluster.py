"""Embeddings -> at most 5 themes (impl 10.3), ranked in code. Short reviews (< 4 words) are excluded from clustering.

Sentiment split: most store reviews are generic praise ("very good app") and, clustered together with the rest, they
fill two of the three top slots with themes nobody can act on (measured on 12 real weeks: only 38% of top-3 reviews were
rated <= 3 stars). So reviews rated <= 3 (or unrated) are clustered into up to 4 themes, the praise forms one theme of
its own, and themes are ranked by pain-weighted volume (`rank_score`). The review counts shown stay raw counts.
Measured on the same 12 weeks the top-3 share of <= 3 star reviews rises to 88%, with more specific themes.
"""

from dataclasses import dataclass

import numpy as np
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import silhouette_score

MAX_THEMES = 5
MAX_NEGATIVE_THEMES = MAX_THEMES - 1  # the praise group takes the fifth slot
MIN_WORDS = 4
NEGATIVE_MAX_RATING = 3
PRAISE_MEAN_RATING = (
    3.5  # a theme whose reviews average above this is praise (same bound the weekly loop uses to merge)
)
MIN_NEGATIVE_TO_SPLIT = 12  # below this the split would leave themes too thin; cluster everything together


def is_substantive(text: str) -> bool:
    return len(text.split()) >= MIN_WORDS


def rank_score(count: int, mean_rating: float) -> float:
    """Volume weighted by how unhappy the reviewers are (floor keeps a large happy theme from vanishing)."""
    return count * max(5.0 - mean_rating, 0.25)


def choose_labels(X: np.ndarray, max_k: int = MAX_THEMES) -> np.ndarray:
    n = len(X)
    if n < 20:
        return np.zeros(n, dtype=int)
    k_range = range(3, max_k + 1) if n >= 30 else range(2, max_k + 1)  # R7
    scored = []
    for k in k_range:
        labels = KMeans(n_clusters=k, n_init=10, random_state=42).fit(X).labels_
        # duplicate reviews ("good app" x 40) can leave k-means with fewer distinct clusters than k; silhouette
        # needs 2 <= clusters <= n-1, so such a fit is skipped instead of crashing the weekly run
        if 2 <= len(set(labels.tolist())) <= n - 1:
            scored.append((float(silhouette_score(X, labels, metric="cosine")), labels))
    if not scored:
        return np.zeros(n, dtype=int)
    labels = max(scored, key=lambda s: s[0])[1]
    assert len(set(labels)) <= max_k
    return np.asarray(labels)


@dataclass
class ThemeResult:
    members: list[int]  # indices into the input arrays
    centroid: np.ndarray
    distances: list[float]  # cosine distance to the centroid, aligned with members
    top_terms: list[str]


def _theme(Xn: np.ndarray, idx: list[int], texts: list[str]) -> ThemeResult:
    centroid = Xn[idx].mean(axis=0)
    centroid = centroid / (np.linalg.norm(centroid) + 1e-9)
    dist = [float(1 - Xn[i] @ centroid) for i in idx]
    order = np.argsort(dist)
    idx, dist = [idx[j] for j in order], [dist[j] for j in order]
    return ThemeResult(idx, centroid, dist, _terms([texts[i] for i in idx]))


def _mean_rating(members: list[int], ratings: list[int | None]) -> float:
    rs = [float(r) for i in members if (r := ratings[i])]
    return float(np.mean(rs)) if rs else 3.0


def cluster_reviews(X: np.ndarray, texts: list[str], ratings: list[int | None]) -> list[ThemeResult]:
    """Themes ranked by `rank_score` (volume weighted by unhappiness), best first."""
    Xn = X / (np.linalg.norm(X, axis=1, keepdims=True) + 1e-9)
    negative = [i for i, r in enumerate(ratings) if r is None or r <= NEGATIVE_MAX_RATING]
    groups: list[list[int]] = []
    if len(negative) >= MIN_NEGATIVE_TO_SPLIT and len(negative) < len(ratings):
        labels = choose_labels(Xn[negative], MAX_NEGATIVE_THEMES)
        for lab in sorted(set(labels.tolist())):
            groups.append([negative[j] for j, label in enumerate(labels) if label == lab])
        neg_set = set(negative)
        groups.append([i for i in range(len(ratings)) if i not in neg_set])
    else:
        labels = choose_labels(Xn)
        groups = [[i for i, label in enumerate(labels) if label == lab] for lab in sorted(set(labels.tolist()))]
    themes = [(_theme(Xn, g, texts), _mean_rating(g, ratings)) for g in groups]
    # A praise theme never outranks a complaint theme, however large: in a week where 85% of reviews are praise its volume would
    # beat every real problem and the pulse would report "users like the app". Praise only fills a top-3 slot when there are
    # fewer than three complaint themes.
    themes.sort(key=lambda t: (t[1] > PRAISE_MEAN_RATING, -rank_score(len(t[0].members), t[1])))
    return [t for t, _ in themes]


def _terms(texts: list[str], n: int = 6) -> list[str]:
    """Extractive keyword step: clustering of short reviews is weak (silhouette ~0.05), so labels also get keywords."""
    if len(texts) < 3:
        return []
    try:
        vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), min_df=2, sublinear_tf=True)
        m = vec.fit_transform(texts)
    except ValueError:
        return []
    scores = np.asarray(m.sum(axis=0)).ravel()
    terms = np.array(vec.get_feature_names_out())
    return [str(t) for t in terms[np.argsort(-scores)[:n]]]
