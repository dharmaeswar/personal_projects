"""Vector retrieval over operations knowledge: a VectorDB stand-in.

A deterministic token-overlap index with a length penalty, so a short
on-topic policy outranks a long loose one. The interface mirrors what a
managed vector store behind a Bedrock knowledge base would expose:
``add`` documents, ``search`` a query, get ranked hits with scores.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> set[str]:
    return set(_TOKEN.findall(text.lower()))


@dataclass
class Hit:
    doc_id: str
    text: str
    score: float


class VectorStore:
    """Small in-memory vector store over (doc_id, text) pairs."""

    def __init__(self) -> None:
        self._docs: list[tuple[str, str, set[str]]] = []

    def add(self, doc_id: str, text: str) -> None:
        self._docs.append((doc_id, text, tokenize(text)))

    def __len__(self) -> int:
        return len(self._docs)

    def search(self, query: str, top_k: int = 3) -> list[Hit]:
        q = tokenize(query)
        if not q:
            return []
        scored: list[Hit] = []
        for doc_id, text, tokens in self._docs:
            overlap = len(q & tokens)
            if overlap == 0:
                continue
            # Jaccard-style overlap with a length penalty for long docs.
            score = overlap / math.sqrt(len(tokens)) * (overlap / len(q))
            scored.append(Hit(doc_id, text, round(score, 4)))
        scored.sort(key=lambda h: h.score, reverse=True)
        return scored[:top_k]


def build_knowledge_store(docs) -> VectorStore:
    store = VectorStore()
    for doc_id, text in docs:
        store.add(doc_id, text)
    return store
