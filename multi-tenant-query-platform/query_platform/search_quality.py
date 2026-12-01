"""Search-quality harness: measure accuracy and latency together.

A search change is only an improvement if both numbers move the right
way, so this module scores a ranker against judged queries and times
it with the same ``LatencyRecorder`` the load harness uses:

- ``JudgedQuery`` — one query plus the documents a human (here, the
  seed data) judged relevant, with grades (2 = highly relevant,
  1 = relevant, 0 = not relevant).
- ``precision_at_k`` / ``recall_at_k`` / ``ndcg_at_k`` — standard
  ranked-retrieval metrics over the graded judgments.
- ``evaluate`` — runs a ranker over a set of judged queries and
  returns per-query and mean metrics.
- ``tradeoff_experiment`` — the latency-vs-accuracy experiment: run
  the same judged queries with a full candidate set and with pruned
  candidate sets (``candidate_limit``), timing every query, and report
  mean nDCG@k and P50/P95 latency side by side. That is the honest
  way to answer "did this change make search faster, and what did it
  cost in accuracy?" — the tradeoff the Space Foundations role asks
  the engineer to reason about.

Judgments here are synthetic seed data, not real user labels.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from .perf import LatencyRecorder, percentile


@dataclass
class JudgedQuery:
    query_text: str
    # doc_id -> grade (2 highly relevant, 1 relevant, 0 not relevant)
    relevant: dict[str, int] = field(default_factory=dict)


def precision_at_k(ranked: list[str], judged: JudgedQuery, k: int) -> float:
    if k <= 0:
        return 0.0
    top = ranked[:k]
    hits = sum(1 for doc_id in top if judged.relevant.get(doc_id, 0) > 0)
    return hits / k


def recall_at_k(ranked: list[str], judged: JudgedQuery, k: int) -> float:
    total_relevant = sum(1 for g in judged.relevant.values() if g > 0)
    if total_relevant == 0:
        return 0.0
    top = ranked[:k]
    hits = sum(1 for doc_id in top if judged.relevant.get(doc_id, 0) > 0)
    return hits / total_relevant


def _dcg(ranked: list[str], judged: JudgedQuery, k: int) -> float:
    total = 0.0
    for i, doc_id in enumerate(ranked[:k]):
        grade = judged.relevant.get(doc_id, 0)
        if grade:
            total += (2 ** grade - 1) / math.log2(i + 2)
    return total


def ndcg_at_k(ranked: list[str], judged: JudgedQuery, k: int) -> float:
    ideal = sorted(judged.relevant, key=lambda d: -judged.relevant[d])
    ideal_dcg = _dcg(ideal, judged, k)
    if ideal_dcg == 0:
        return 0.0
    return _dcg(ranked, judged, k) / ideal_dcg


def evaluate(ranker, tenant: str, collection: str,
             judged_queries: list[JudgedQuery], k: int = 10,
             limit: int = 10, candidate_limit: int | None = None,
             freshness_weight: float = 0.0) -> dict:
    """Run the ranker over judged queries; return mean + per-query metrics."""
    per_query = []
    for judged in judged_queries:
        ranked = [doc_id for doc_id, _ in ranker.search(
            tenant, collection, judged.query_text, limit=limit,
            candidate_limit=candidate_limit, freshness_weight=freshness_weight)]
        per_query.append({
            "query": judged.query_text,
            "precision@k": round(precision_at_k(ranked, judged, k), 4),
            "recall@k": round(recall_at_k(ranked, judged, k), 4),
            "ndcg@k": round(ndcg_at_k(ranked, judged, k), 4),
            "ranked": ranked,
        })
    n = len(per_query) or 1
    return {
        "k": k,
        "queries": len(per_query),
        "mean_precision@k": round(sum(p["precision@k"] for p in per_query) / n, 4),
        "mean_recall@k": round(sum(p["recall@k"] for p in per_query) / n, 4),
        "mean_ndcg@k": round(sum(p["ndcg@k"] for p in per_query) / n, 4),
        "per_query": per_query,
    }


def tradeoff_experiment(ranker, tenant: str, collection: str,
                        judged_queries: list[JudgedQuery], k: int = 10,
                        candidate_limits: list[int | None] | None = None) -> list[dict]:
    """Latency vs accuracy for full vs pruned candidate sets.

    Returns one row per candidate limit: mean nDCG@k, mean P@k, and
    P50/P95 query latency in ms. ``None`` means no pruning (the full
    candidate set is scored).
    """
    if candidate_limits is None:
        candidate_limits = [None, 50, 20, 10]
    rows = []
    for limit in candidate_limits:
        recorder = LatencyRecorder()
        per_query = []
        for judged in judged_queries:
            start = time.perf_counter()
            ranked = [doc_id for doc_id, _ in ranker.search(
                tenant, collection, judged.query_text, limit=10,
                candidate_limit=limit)]
            recorder.record("search", (time.perf_counter() - start) * 1000)
            per_query.append({
                "precision@k": precision_at_k(ranked, judged, k),
                "ndcg@k": ndcg_at_k(ranked, judged, k),
            })
        n = len(per_query) or 1
        latency = recorder.summary()["search"]
        rows.append({
            "candidate_limit": limit if limit is not None else "full",
            "mean_ndcg@k": round(sum(p["ndcg@k"] for p in per_query) / n, 4),
            "mean_precision@k": round(sum(p["precision@k"] for p in per_query) / n, 4),
            "p50_ms": round(latency["p50_ms"], 3) if latency["p50_ms"] is not None else None,
            "p95_ms": round(latency["p95_ms"], 3) if latency["p95_ms"] is not None else None,
        })
    return rows
