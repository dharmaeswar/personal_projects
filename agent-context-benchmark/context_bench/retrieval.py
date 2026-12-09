"""Keyword (TF-IDF cosine) retrieval over the knowledge corpus.

The baseline is deliberately keyword-only: it ranks by topical overlap
and ignores trust and freshness. That mirrors the failure mode the
benchmark measures — an agent handed the right keywords but the wrong
context, because the top hits are stale notes and low-trust messages.
"""

import math
from collections import Counter


def _idf(corpus):
    doc_count = len(corpus)
    df = Counter()
    for item in corpus:
        for token in set(item.tokens()):
            df[token] += 1
    return {
        token: math.log(1.0 + doc_count / (1.0 + count))
        for token, count in df.items()
    }


class Retriever:
    """TF-IDF cosine retriever with optional trust/freshness blending."""

    def __init__(self, corpus):
        self.corpus = corpus
        self.idf = _idf(corpus)
        self.vectors = {
            item.id: self._vector(item.tokens()) for item in corpus
        }

    def _vector(self, tokens):
        counts = Counter(tokens)
        total = len(tokens)
        return {
            token: (count / total) * self.idf.get(token, 0.0)
            for token, count in counts.items()
        }

    @staticmethod
    def _cosine(vec_a, vec_b):
        common = set(vec_a) & set(vec_b)
        dot = sum(vec_a[t] * vec_b[t] for t in common)
        norm_a = math.sqrt(sum(v * v for v in vec_a.values()))
        norm_b = math.sqrt(sum(v * v for v in vec_b.values()))
        if norm_a == 0.0 or norm_b == 0.0:
            return 0.0
        return dot / (norm_a * norm_b)

    def score(self, item, query, trust_weight=0.0, freshness_weight=0.0):
        """Keyword score blended with trust and freshness signals."""
        query_vec = self._vector(query.split())
        keyword = self._cosine(self.vectors[item.id], query_vec)
        return (
            keyword
            + trust_weight * item.trust
            + freshness_weight * item.freshness()
        )

    def retrieve(self, query, k=5, trust_weight=0.0, freshness_weight=0.0):
        """Return the top-k (item, score) pairs for the query."""
        scored = [
            (item, self.score(item, query, trust_weight, freshness_weight))
            for item in self.corpus
        ]
        scored.sort(key=lambda pair: (-pair[1], pair[0].id))
        return scored[:k]
