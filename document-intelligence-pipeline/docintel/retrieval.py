"""Retrieval: a TF-IDF index over extracted document text.

The information-retrieval half of document understanding: given a query,
rank documents by cosine similarity of TF-IDF vectors built from the
machine-readable text the pipeline produced. Deterministic, plain Python,
no model downloads.
"""

from __future__ import annotations

import math
import re

_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text):
    return _TOKEN.findall(text.lower())


class TfIdfIndex:
    def __init__(self):
        self.doc_ids = []
        self.vectors = {}   # doc_id -> {term: tf-idf weight}
        self.norms = {}     # doc_id -> vector norm
        self.idf = {}

    def build(self, documents):
        """documents: list of (doc_id, text)."""
        df = {}
        tf = {}
        for doc_id, text in documents:
            terms = tokenize(text)
            counts = {}
            for t in terms:
                counts[t] = counts.get(t, 0) + 1
            tf[doc_id] = counts
            for t in counts:
                df[t] = df.get(t, 0) + 1
        n = len(documents)
        self.idf = {t: math.log(1 + n / d) for t, d in df.items()}
        self.doc_ids = [d for d, _ in documents]
        for doc_id, counts in tf.items():
            vec = {}
            total = sum(counts.values())
            for t, c in counts.items():
                vec[t] = (c / total) * self.idf[t]
            self.vectors[doc_id] = vec
            self.norms[doc_id] = math.sqrt(sum(v * v for v in vec.values()))

    def search(self, query, top_k=3):
        """Return [(doc_id, score)] ranked by cosine similarity."""
        qterms = tokenize(query)
        if not qterms:
            return []
        qcounts = {}
        for t in qterms:
            qcounts[t] = qcounts.get(t, 0) + 1
        qvec = {t: (c / len(qterms)) * self.idf.get(t, 0.0)
                for t, c in qcounts.items() if t in self.idf}
        qnorm = math.sqrt(sum(v * v for v in qvec.values()))
        if qnorm == 0:
            return []
        scored = []
        for doc_id in self.doc_ids:
            vec = self.vectors[doc_id]
            dot = sum(qvec.get(t, 0.0) * w for t, w in vec.items())
            denom = qnorm * self.norms[doc_id]
            if denom > 0 and dot > 0:
                scored.append((doc_id, dot / denom))
        scored.sort(key=lambda s: -s[1])
        return scored[:top_k]
