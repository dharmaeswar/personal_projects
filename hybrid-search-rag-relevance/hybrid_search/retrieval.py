"""Hybrid retrieval: BM25 keyword search + TF-IDF vector search, fused with
reciprocal rank fusion (RRF).

The TF-IDF cosine side is a LOCAL stand-in for a semantic embedding index:
it ranks by the same vector-space idea (term-weighted cosine similarity)
without a model download or an API call, so the fusion, re-ranking, and
measurement code is exercised exactly as it would be against real vectors.
Nothing here claims a production embedding model was used.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .corpus import Document, tokenize


@dataclass
class ScoredDoc:
    doc: Document
    score: float


class BM25Index:
    """Classic BM25 (k1=1.5, b=0.75) over the corpus."""

    def __init__(self, docs: list[Document], k1: float = 1.5, b: float = 0.75):
        self.docs = docs
        self.k1 = k1
        self.b = b
        self._doc_tokens = [tokenize(d.text()) for d in docs]
        self._doc_len = [len(t) for t in self._doc_tokens]
        self._avg_len = sum(self._doc_len) / max(1, len(self._doc_len))
        df: dict[str, int] = {}
        for tokens in self._doc_tokens:
            for term in set(tokens):
                df[term] = df.get(term, 0) + 1
        self._df = df
        self._n = len(docs)

    def _idf(self, term: str) -> float:
        df = self._df.get(term, 0)
        return math.log(1 + (self._n - df + 0.5) / (df + 0.5))

    def search(self, query: str, top_k: int = 10) -> list[ScoredDoc]:
        q_terms = tokenize(query)
        out: list[ScoredDoc] = []
        for doc, tokens, length in zip(self.docs, self._doc_tokens, self._doc_len):
            score = 0.0
            for term in q_terms:
                tf = tokens.count(term)
                if tf == 0:
                    continue
                denom = tf + self.k1 * (1 - self.b + self.b * length / self._avg_len)
                score += self._idf(term) * tf * (self.k1 + 1) / denom
            out.append(ScoredDoc(doc, score))
        out.sort(key=lambda s: (-s.score, s.doc.doc_id))
        return out[:top_k]


class TfidfVectorIndex:
    """TF-IDF vectors with cosine similarity — the local stand-in for a
    semantic (embedding) vector index."""

    def __init__(self, docs: list[Document]):
        self.docs = docs
        n = len(docs)
        df: dict[str, int] = {}
        doc_tokens = [tokenize(d.text()) for d in docs]
        for tokens in doc_tokens:
            for term in set(tokens):
                df[term] = df.get(term, 0) + 1
        self._idf = {t: math.log((n + 1) / (c + 1)) + 1.0 for t, c in df.items()}
        self._vectors: list[dict[str, float]] = []
        for tokens in doc_tokens:
            vec: dict[str, float] = {}
            for term in tokens:
                vec[term] = vec.get(term, 0.0) + 1.0
            for term in vec:
                vec[term] = vec[term] * self._idf.get(term, 1.0)
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            self._vectors.append({t: v / norm for t, v in vec.items()})

    def _query_vector(self, query: str) -> dict[str, float]:
        vec: dict[str, float] = {}
        for term in tokenize(query):
            vec[term] = vec.get(term, 0.0) + 1.0
        for term in vec:
            vec[term] = vec[term] * self._idf.get(term, 1.0)
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        return {t: v / norm for t, v in vec.items()}

    def search(self, query: str, top_k: int = 10) -> list[ScoredDoc]:
        q = self._query_vector(query)
        out: list[ScoredDoc] = []
        for doc, vec in zip(self.docs, self._vectors):
            score = sum(q.get(t, 0.0) * w for t, w in vec.items())
            out.append(ScoredDoc(doc, score))
        out.sort(key=lambda s: (-s.score, s.doc.doc_id))
        return out[:top_k]


def reciprocal_rank_fusion(
    rankings: list[list[ScoredDoc]], k: int = 60, top_k: int = 10
) -> list[ScoredDoc]:
    """Fuse several ranked lists with RRF: score(doc) = sum 1 / (k + rank).
    Rank is 1-based. Ties break on doc_id so results are deterministic."""
    fused: dict[str, float] = {}
    by_id: dict[str, Document] = {}
    for ranking in rankings:
        for rank, scored in enumerate(ranking, start=1):
            fused[scored.doc.doc_id] = fused.get(scored.doc.doc_id, 0.0) + 1.0 / (k + rank)
            by_id[scored.doc.doc_id] = scored.doc
    ordered = sorted(fused.items(), key=lambda kv: (-kv[1], kv[0]))
    return [ScoredDoc(by_id[doc_id], score) for doc_id, score in ordered[:top_k]]


class HybridSearch:
    """One search object holding both indexes; `search` returns the RRF-fused
    hybrid ranking, with the per-side rankings available for inspection."""

    def __init__(self, docs: list[Document]):
        self.bm25 = BM25Index(docs)
        self.vector = TfidfVectorIndex(docs)

    def search(self, query: str, top_k: int = 10) -> dict[str, list[ScoredDoc]]:
        keyword = self.bm25.search(query, top_k=top_k)
        semantic = self.vector.search(query, top_k=top_k)
        return {
            "keyword": keyword,
            "semantic": semantic,
            "hybrid": reciprocal_rank_fusion([keyword, semantic], top_k=top_k),
        }
