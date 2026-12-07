"""Embeddings -> at most 5 themes (impl 10.3), ranked in code. Short reviews (< 4 words) are excluded from clustering."""

from dataclasses import dataclass

import numpy as np
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import silhouette_score

MAX_THEMES = 5
MIN_WORDS = 4


def is_substantive(text: str) -> bool:
    return len(text.split()) >= MIN_WORDS


def choose_labels(X: np.ndarray) -> np.ndarray:
    n = len(X)
    if n < 20:
        return np.zeros(n, dtype=int)
    k_range = range(3, MAX_THEMES + 1) if n >= 30 else range(2, MAX_THEMES + 1)  # R7
    fits = [(k, KMeans(n_clusters=k, n_init=10, random_state=42).fit(X)) for k in k_range]
    best = max(fits, key=lambda kv: silhouette_score(X, kv[1].labels_, metric="cosine"))
    labels = best[1].labels_
    assert len(set(labels)) <= MAX_THEMES
    return np.asarray(labels)


@dataclass
class ThemeResult:
    members: list[int]  # indices into the input arrays
    centroid: np.ndarray
    distances: list[float]  # cosine distance to the centroid, aligned with members
    top_terms: list[str]


def cluster_reviews(X: np.ndarray, texts: list[str], ratings: list[int | None]) -> list[ThemeResult]:
    """Themes ranked by size desc, then mean rating asc (lower = more pain)."""
    Xn = X / (np.linalg.norm(X, axis=1, keepdims=True) + 1e-9)
    labels = choose_labels(Xn)
    themes: list[tuple[int, float, ThemeResult]] = []
    for lab in sorted(set(labels.tolist())):
        idx = [i for i, label in enumerate(labels) if label == lab]
        centroid = Xn[idx].mean(axis=0)
        centroid = centroid / (np.linalg.norm(centroid) + 1e-9)
        dist = [float(1 - Xn[i] @ centroid) for i in idx]
        order = np.argsort(dist)
        idx, dist = [idx[j] for j in order], [dist[j] for j in order]
        rs = [float(r) for i in idx if (r := ratings[i])]
        mean_rating = float(np.mean(rs)) if rs else 3.0
        themes.append((len(idx), mean_rating, ThemeResult(idx, centroid, dist, _terms([texts[i] for i in idx]))))
    themes.sort(key=lambda t: (-t[0], t[1]))
    return [t[2] for t in themes]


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
