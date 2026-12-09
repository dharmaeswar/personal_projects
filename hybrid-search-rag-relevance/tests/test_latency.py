"""Tests for query-latency measurement (hybrid_search.latency)."""
import pytest

from hybrid_search import build_corpus, build_queries
from hybrid_search.latency import (
    DEFAULT_P95_BUDGET_MS,
    latency_report,
    summarize,
    time_queries,
)
from hybrid_search.retrieval import HybridSearch


def test_summarize_known_values():
    summary = summarize([10.0, 20.0, 30.0, 40.0])
    assert summary["n"] == 4
    assert summary["mean_ms"] == 25.0
    assert summary["p50_ms"] == 25.0
    assert summary["max_ms"] == 40.0
    assert summary["p95_ms"] == pytest.approx(38.5)


def test_summarize_single_value():
    summary = summarize([7.5])
    assert summary["n"] == 1
    assert summary["mean_ms"] == 7.5
    assert summary["p50_ms"] == 7.5
    assert summary["p95_ms"] == 7.5
    assert summary["max_ms"] == 7.5


def test_summarize_empty_list_returns_zeros():
    summary = summarize([])
    assert summary == {"n": 0, "mean_ms": 0.0, "p50_ms": 0.0,
                       "p95_ms": 0.0, "max_ms": 0.0}


def test_time_queries_returns_one_latency_per_query_per_repeat():
    search = HybridSearch(build_corpus())
    queries = build_queries()
    latencies = time_queries(lambda q: search.bm25.search(q, top_k=5),
                             queries, repeats=3)
    assert len(latencies) == len(queries) * 3
    assert all(lat >= 0.0 for lat in latencies)


def test_latency_report_covers_all_four_methods():
    search = HybridSearch(build_corpus())
    report = latency_report(search, build_queries(), repeats=2)
    for method in ("keyword", "vector", "hybrid", "reranked"):
        assert method in report
        assert report[method]["n"] == len(build_queries()) * 2
        assert report[method]["p95_ms"] >= report[method]["p50_ms"] >= 0.0
        assert report[method]["max_ms"] >= report[method]["p95_ms"]


def test_latency_report_budget_check_matches_threshold():
    search = HybridSearch(build_corpus())
    queries = build_queries()
    generous = latency_report(search, queries, repeats=1,
                              p95_budget_ms=10_000.0)
    assert generous["budget"]["within_budget"] is True
    assert generous["budget"]["p95_budget_ms"] == 10_000.0
    strict = latency_report(search, queries, repeats=1, p95_budget_ms=0.0)
    assert strict["budget"]["within_budget"] is False


def test_latency_report_default_budget_is_positive():
    assert DEFAULT_P95_BUDGET_MS > 0


def test_reranked_path_stays_within_default_budget_on_seeded_corpus():
    search = HybridSearch(build_corpus())
    report = latency_report(search, build_queries(), repeats=2)
    assert report["budget"]["within_budget"] is True
