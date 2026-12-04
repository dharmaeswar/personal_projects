"""Deterministic RAG retrieval: TF-IDF-weighted token-overlap ranking.

No live model is called. Each passage is scored by the inverse-document-
frequency-weighted overlap between the query tokens and the passage
tokens, normalised by passage length so a short on-topic document
outranks a long loose one. The ranking is fully reproducible offline.
A production deployment replaces ``score`` with a real embedding model;
the retrieval interface and the citation behaviour stay the same: every
retrieved passage carries its document id so answers can cite evidence.
"""
from __future__ import annotations

import math
import re

MIN_SCORE = 0.05

# Generic words carry no topical signal; counting them would let an
# unrelated question ("What is the weather on Mars?") retrieve documents
# just because they share "the" or "is".
STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "what",
    "how", "why", "when", "where", "who", "on", "in", "of", "to", "for",
    "and", "or", "do", "does", "did", "it", "its", "this", "that", "with",
    "by", "at", "from", "as", "not", "no", "if", "then", "than",
}


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower())
            if t not in STOPWORDS]


class RetrievalIndex:
    """In-memory RAG index over (doc_id, title, text) passages."""

    def __init__(self, passages: list[tuple[str, str, str]]) -> None:
        self._passages = passages
        self._doc_tokens = [set(_tokens(f"{title} {text}"))
                            for _, title, text in passages]
        n = max(len(passages), 1)
        df: dict[str, int] = {}
        for tokens in self._doc_tokens:
            for token in tokens:
                df[token] = df.get(token, 0) + 1
        # IDF with smoothing; tokens appearing in every document score ~0.
        self._idf = {t: math.log((n + 1) / (c + 0.5)) + 1.0 for t, c in df.items()}

    def _score(self, query_tokens: set[str], doc_tokens: set[str]) -> float:
        shared = query_tokens & doc_tokens
        if not shared:
            return 0.0
        weight = sum(self._idf.get(t, 1.0) for t in shared)
        return weight / math.sqrt(len(doc_tokens))

    def retrieve(self, query: str, top_k: int = 3) -> list[dict[str, object]]:
        query_tokens = set(_tokens(query))
        if not query_tokens:
            return []
        scored = sorted(
            ((self._score(query_tokens, doc_tokens), doc_id, title, text)
             for doc_tokens, (doc_id, title, text)
             in zip(self._doc_tokens, self._passages)),
            key=lambda row: row[0], reverse=True)
        return [{"score": round(score, 4), "doc_id": doc_id, "title": title,
                 "text": text}
                for score, doc_id, title, text in scored[:top_k]
                if score > MIN_SCORE]
