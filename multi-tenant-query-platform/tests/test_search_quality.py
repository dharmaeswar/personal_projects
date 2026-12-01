"""Tests for the search-quality harness (Space Foundations extension)."""

from query_platform.index import InvertedIndex
from query_platform.ranking import Ranker
from query_platform.search_quality import (
    JudgedQuery, evaluate, ndcg_at_k, precision_at_k, recall_at_k,
    tradeoff_experiment,
)
from query_platform.store import DocumentStore


def _ranker():
    store = DocumentStore()
    index = InvertedIndex()
    docs = [
        ("f1", {"title": "laptop setup guide", "body": "setup your laptop step by step"}),
        ("f2", {"title": "hardware checklist", "body": "laptop laptop laptop setup setup steps"}),
        ("f3", {"title": "travel policy", "body": "flights hotels and expenses"}),
    ]
    for doc_id, fields in docs:
        store.insert("t", "space", doc_id, 1, fields)
        index.index_document("t", "space", doc_id, fields)
    return Ranker(store, index)


def test_precision_recall_ndcg_on_judged_query():
    judged = JudgedQuery("laptop setup", {"f1": 2, "f2": 1})
    ranked = ["f1", "f2", "f3"]
    assert precision_at_k(ranked, judged, 2) == 1.0
    assert recall_at_k(ranked, judged, 2) == 1.0
    assert ndcg_at_k(ranked, judged, 2) == 1.0
    # Worst order: the irrelevant doc first still scores below perfect.
    assert ndcg_at_k(["f3", "f2", "f1"], judged, 3) < 1.0


def test_evaluate_reports_means():
    r = _ranker()
    judged = [
        JudgedQuery("laptop setup", {"f1": 2, "f2": 1}),
        JudgedQuery("travel policy", {"f3": 2}),
    ]
    result = evaluate(r, "t", "space", judged, k=2)
    assert result["queries"] == 2
    assert result["mean_ndcg@k"] > 0.9
    assert result["mean_precision@k"] > 0.0
    assert len(result["per_query"]) == 2


def test_tradeoff_experiment_returns_one_row_per_limit():
    r = _ranker()
    judged = [JudgedQuery("laptop setup", {"f1": 2, "f2": 1})]
    rows = tradeoff_experiment(r, "t", "space", judged, k=2,
                               candidate_limits=[None, 1])
    assert [row["candidate_limit"] for row in rows] == ["full", 1]
    for row in rows:
        assert row["p50_ms"] is not None and row["p95_ms"] is not None
    # Pruning to 1 candidate cannot beat the full set on nDCG here:
    # only f1 is returned, so recall of f2 is lost.
    assert rows[1]["mean_ndcg@k"] <= rows[0]["mean_ndcg@k"]
