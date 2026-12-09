"""Query-latency measurement for the hybrid search stack.

Box's Search Relevance work is explicit that milliseconds matter: every
retrieval stage (keyword, vector, fusion, re-ranking) has to earn its place
in a real-time query path. This module times each stage over the graded
query set and reports mean / p50 / p95 / max per method, plus whether the
hybrid + re-ranked path stays inside a stated p95 budget.

Honest limits: these are in-process timings on a 12-document seeded corpus
on one machine. They measure the *relative* cost of each stage (does the
re-ranker cost 2x the fusion step, or 2%?) — they are NOT a claim about
production latency at Box scale, where network, index size, and concurrency
dominate. The numbers are only meaningful as a regression signal: if a later
change doubles p95, something in the query path got slower.
"""
from __future__ import annotations

import time
from typing import Callable

from .corpus import Query
from .rerank import rerank
from .retrieval import HybridSearch

# Default p95 budget for the full hybrid + re-ranked path, in milliseconds.
# Generous for a local 12-doc corpus; the point is the check exists and is
# wired into the demo, not that the number is a production SLO.
DEFAULT_P95_BUDGET_MS = 50.0


def summarize(latencies_ms: list[float]) -> dict:
    """Mean / p50 / p95 / max over a list of per-query latencies (ms)."""
    if not latencies_ms:
        return {"n": 0, "mean_ms": 0.0, "p50_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0}
    ordered = sorted(latencies_ms)

    def percentile(p: float) -> float:
        if len(ordered) == 1:
            return ordered[0]
        rank = p / 100.0 * (len(ordered) - 1)
        low = int(rank)
        high = min(low + 1, len(ordered) - 1)
        frac = rank - low
        return ordered[low] * (1 - frac) + ordered[high] * frac

    return {
        "n": len(latencies_ms),
        "mean_ms": round(sum(ordered) / len(ordered), 4),
        "p50_ms": round(percentile(50), 4),
        "p95_ms": round(percentile(95), 4),
        "max_ms": round(ordered[-1], 4),
    }


def time_queries(fn: Callable[[str], object], queries: list[Query],
                 repeats: int = 5) -> list[float]:
    """Time `fn(query_text)` over every query, `repeats` times each.

    Returns one latency in milliseconds per (query, repeat) pair. The
    return value of `fn` is discarded — this measures cost, not quality.
    """
    latencies: list[float] = []
    for query in queries:
        for _ in range(repeats):
            start = time.perf_counter()
            fn(query.text)
            latencies.append((time.perf_counter() - start) * 1000.0)
    return latencies


def latency_report(search: HybridSearch, queries: list[Query],
                   top_k: int = 5, repeats: int = 5,
                   p95_budget_ms: float = DEFAULT_P95_BUDGET_MS) -> dict:
    """Per-method latency summary for keyword / vector / hybrid / re-ranked.

    Each method is timed end-to-end as the demo calls it, so the numbers
    include fusion (hybrid) and feature re-scoring (re-ranked) on top of
    the base retrieval cost.
    """
    methods: dict[str, Callable[[str], object]] = {
        "keyword": lambda q: search.bm25.search(q, top_k=top_k),
        "vector": lambda q: search.vector.search(q, top_k=top_k),
        "hybrid": lambda q: search.search(q, top_k=top_k)["hybrid"],
        "reranked": lambda q: rerank(q, search.search(q, top_k=top_k)["hybrid"],
                                     top_k=top_k),
    }
    report: dict[str, dict] = {}
    for name, fn in methods.items():
        report[name] = summarize(time_queries(fn, queries, repeats=repeats))
    reranked_p95 = report["reranked"]["p95_ms"]
    report["budget"] = {
        "p95_budget_ms": p95_budget_ms,
        "reranked_p95_ms": reranked_p95,
        "within_budget": reranked_p95 <= p95_budget_ms,
    }
    return report
