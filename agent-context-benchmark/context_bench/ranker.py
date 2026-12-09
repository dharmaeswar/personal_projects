"""Learned context ranker: a small logistic-regression model.

Features per (query, item) pair: TF-IDF cosine, trust, freshness, whether
the item is a recorded decision, and whether it is a doc. The ranker is
trained on the train tasks (needed items are positives, other top
keyword hits are negatives) and learns how much to weight trust and
freshness against raw keyword overlap. Standard library only.
"""

import math

from .retrieval import Retriever


def features(retriever, item, query):
    """Feature vector for one (query, item) pair."""
    keyword = retriever.score(item, query)
    return [
        keyword,
        item.trust,
        item.freshness(),
        1.0 if item.kind == "decision" else 0.0,
        1.0 if item.kind == "doc" else 0.0,
    ]


def _sigmoid(x):
    if x < -30.0:
        return 0.0
    if x > 30.0:
        return 1.0
    return 1.0 / (1.0 + math.exp(-x))


class Ranker:
    """Logistic-regression ranker over context-selection features."""

    def __init__(self):
        self.weights = None
        self.mean = None
        self.std = None

    def train(self, retriever, tasks, corpus_by_id, epochs=400, lr=0.5):
        """Fit on train tasks: positives are needed items, negatives are
        other items the keyword retriever surfaced for the same query."""
        rows = []
        for task in tasks:
            needed = set(task.needed_ids)
            top = retriever.retrieve(task.query, k=20)
            for item, _ in top:
                rows.append(
                    (features(retriever, item, task.query),
                     1.0 if item.id in needed else 0.0)
                )
        n_feat = len(rows[0][0])
        self.mean = [
            sum(r[0][j] for r in rows) / len(rows) for j in range(n_feat)
        ]
        self.std = []
        for j in range(n_feat):
            var = sum((r[0][j] - self.mean[j]) ** 2 for r in rows) / len(rows)
            self.std.append(math.sqrt(var) or 1.0)
        self.weights = [0.0] * (n_feat + 1)  # last weight is the bias
        for _ in range(epochs):
            grads = [0.0] * (n_feat + 1)
            for feats, label in rows:
                scaled = [
                    (feats[j] - self.mean[j]) / self.std[j]
                    for j in range(n_feat)
                ]
                z = sum(
                    self.weights[j] * scaled[j] for j in range(n_feat)
                ) + self.weights[n_feat]
                err = _sigmoid(z) - label
                for j in range(n_feat):
                    grads[j] += err * scaled[j]
                grads[n_feat] += err
            n = len(rows)
            self.weights = [
                w - lr * g / n for w, g in zip(self.weights, grads)
            ]
        return self

    def score(self, retriever, item, query):
        """Predicted probability the item is needed context."""
        if self.weights is None:
            raise ValueError("Ranker must be trained before scoring")
        feats = features(retriever, item, query)
        n_feat = len(feats)
        scaled = [
            (feats[j] - self.mean[j]) / self.std[j] for j in range(n_feat)
        ]
        z = sum(
            self.weights[j] * scaled[j] for j in range(n_feat)
        ) + self.weights[n_feat]
        return _sigmoid(z)

    def retrieve(self, retriever, query, k=5, candidate_pool=20):
        """Re-rank the keyword retriever's top candidates with the model."""
        candidates = retriever.retrieve(query, k=candidate_pool)
        scored = [
            (item, self.score(retriever, item, query))
            for item, _ in candidates
        ]
        scored.sort(key=lambda pair: (-pair[1], pair[0].id))
        return scored[:k]
