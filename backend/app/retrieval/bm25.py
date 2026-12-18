"""Okapi BM25 on a scipy sparse matrix.

Same scoring as `rank_bm25.BM25Okapi` (k1=1.5, b=0.75, negative idf floored at 0.25 * mean idf; verified to 1e-5 on
the real index) but the per-document weights are precomputed once, so a query is one sparse row-sum:
about 3 ms instead of 150 ms over 48k chunks, and a fraction of the memory (no per-document term dictionaries).
"""

from array import array
from collections.abc import Iterable

import numpy as np
import scipy.sparse as sp


class SparseBM25:
    def __init__(self, docs: Iterable[list[str]], k1: float = 1.5, b: float = 0.75, epsilon: float = 0.25) -> None:
        """`docs` may be a generator: documents are tokenised one at a time and never held all at once."""
        vocab: dict[str, int] = {}
        rows, cols, vals = array("i"), array("i"), array("f")  # typed arrays: ~12 bytes per nonzero, not ~70
        lengths = array("f")
        for i, doc in enumerate(docs):
            lengths.append(len(doc))
            counts: dict[str, int] = {}
            for w in doc:
                counts[w] = counts.get(w, 0) + 1
            for w, c in counts.items():
                rows.append(vocab.setdefault(w, len(vocab)))
                cols.append(i)
                vals.append(c)
        n = len(lengths)
        doc_len = np.frombuffer(lengths, dtype=np.float32) if n else np.zeros(0, dtype=np.float32)
        tf = sp.csr_matrix(
            (
                np.frombuffer(vals, dtype=np.float32),
                (np.frombuffer(rows, dtype=np.int32), np.frombuffer(cols, dtype=np.int32)),
            ),
            shape=(max(len(vocab), 1), max(n, 1)),
        )  # term x document
        df = np.diff(tf.indptr).astype(np.float64)
        idf = np.log((n - df + 0.5) / (df + 0.5))
        idf[idf < 0] = epsilon * (idf.mean() if len(idf) else 0.0)
        avgdl = float(doc_len.mean()) if n else 1.0
        coo = tf.tocoo()
        norm = coo.data + k1 * (1 - b + b * doc_len[coo.col] / avgdl)
        weights = (coo.data * (k1 + 1) / norm) * idf[coo.row].astype(np.float32)
        self.matrix = sp.csr_matrix((weights.astype(np.float32), (coo.row, coo.col)), shape=tf.shape)
        self.vocab = vocab
        self.n_docs = n

    def get_scores(self, query_tokens: list[str]) -> np.ndarray:
        ids = [self.vocab[w] for w in query_tokens if w in self.vocab]  # repeated query terms count repeatedly
        if not ids:
            return np.zeros(self.n_docs, dtype=np.float32)
        return np.asarray(self.matrix[ids].sum(axis=0)).ravel()[: self.n_docs]
