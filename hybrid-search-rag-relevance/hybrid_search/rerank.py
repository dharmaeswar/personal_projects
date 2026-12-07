"""Feature-based re-ranker and relevance measurement.

The re-ranker is a deterministic weighted feature scorer — a local stand-in
for a cross-encoder re-ranker: it re-scores the hybrid top-k on signals a
cross-encoder would learn (term overlap, title match, phrase match, freshness,
length), with the weights written down in the code so the behaviour is
inspectable. It never invents a model score.

Relevance metrics (precision@k, recall@k, nDCG@k, MRR) run against the graded
judgments in the corpus, so hybrid vs keyword-only vs vector-only quality can
be compared on the same queries with real numbers.
"""
from __future__ import annotations

import math

from .corpus import Query, tokenize
from .retrieval import ScoredDoc

# Weights sum to 1.0. Documented so a reviewer can see exactly what the
# re-ranker values: retrieval rank first (rank-based, because RRF scores
# compress toward the top and a normalized score would let the smaller
# features swamp the retrieval signal), then title/phrase evidence,
# then freshness, with a small penalty for very long documents.
WEIGHTS = {
    "retrieval": 0.55,   # 1 / (1 + rank) in the hybrid ranking
    "title": 0.15,       # query terms appearing in the title
    "phrase": 0.15,      # exact query phrase present in the text
    "freshness": 0.05,   # recently updated documents score higher
    "length": 0.10,      # concise documents score slightly higher
}


def rerank(query: str, ranked: list[ScoredDoc], top_k: int = 5) -> list[ScoredDoc]:
    """Re-score `ranked` (a hybrid ranking) and return the top_k in the new
    order. Deterministic: ties break on doc_id."""
    if not ranked:
        return []
    q_terms = set(tokenize(query))
    q_phrase = " ".join(tokenize(query))
    rescored: list[ScoredDoc] = []
    for rank, scored in enumerate(ranked):
        ret = 1.0 / (1.0 + rank)  # rank-based: rank 0 -> 1.0, rank 1 -> 0.5, ...
        doc = scored.doc
        title_terms = set(tokenize(doc.title))
        title_hit = len(q_terms & title_terms) / max(1, len(q_terms))
        phrase_hit = 1.0 if q_phrase and q_phrase in doc.text().lower() else 0.0
        freshness = 1.0 / (1.0 + doc.age_days / 30.0)
        length = 1.0 / (1.0 + len(doc.text()) / 500.0)
        score = (
            WEIGHTS["retrieval"] * ret
            + WEIGHTS["title"] * title_hit
            + WEIGHTS["phrase"] * phrase_hit
            + WEIGHTS["freshness"] * freshness
            + WEIGHTS["length"] * length
        )
        rescored.append(ScoredDoc(doc, score))
    rescored.sort(key=lambda s: (-s.score, s.doc.doc_id))
    return rescored[:top_k]


def precision_at_k(ranked: list[ScoredDoc], judged: dict[str, int], k: int) -> float:
    top = ranked[:k]
    if not top:
        return 0.0
    hits = sum(1 for s in top if judged.get(s.doc.doc_id, 0) > 0)
    return hits / len(top)


def recall_at_k(ranked: list[ScoredDoc], judged: dict[str, int], k: int) -> float:
    relevant = sum(1 for grade in judged.values() if grade > 0)
    if relevant == 0:
        return 0.0
    hits = sum(1 for s in ranked[:k] if judged.get(s.doc.doc_id, 0) > 0)
    return hits / relevant


def ndcg_at_k(ranked: list[ScoredDoc], judged: dict[str, int], k: int) -> float:
    gains = [judged.get(s.doc.doc_id, 0) for s in ranked[:k]]
    dcg = sum(g / math.log2(i + 2) for i, g in enumerate(gains))
    ideal = sorted(judged.values(), reverse=True)[:k]
    idcg = sum(g / math.log2(i + 2) for i, g in enumerate(ideal))
    return dcg / idcg if idcg > 0 else 0.0


def reciprocal_rank(ranked: list[ScoredDoc], judged: dict[str, int]) -> float:
    for i, s in enumerate(ranked, start=1):
        if judged.get(s.doc.doc_id, 0) > 0:
            return 1.0 / i
    return 0.0


def evaluate(rankings: dict[str, list[ScoredDoc]], queries: list[Query], k: int = 5) -> dict[str, float]:
    """Mean precision@k, recall@k, nDCG@k, and MRR for one ranking."""
    if not queries:
        return {"precision@k": 0.0, "recall@k": 0.0, "ndcg@k": 0.0, "mrr": 0.0}
    p = sum(precision_at_k(rankings[q.query_id], q.judged, k) for q in queries) / len(queries)
    r = sum(recall_at_k(rankings[q.query_id], q.judged, k) for q in queries) / len(queries)
    n = sum(ndcg_at_k(rankings[q.query_id], q.judged, k) for q in queries) / len(queries)
    m = sum(reciprocal_rank(rankings[q.query_id], q.judged) for q in queries) / len(queries)
    return {"precision@k": p, "recall@k": r, "ndcg@k": n, "mrr": m}
