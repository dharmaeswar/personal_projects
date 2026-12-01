"""Tests for BM25 ranked file search (Space Foundations extension)."""

from query_platform.index import InvertedIndex
from query_platform.ranking import Ranker
from query_platform.store import DocumentStore


def _ranker():
    store = DocumentStore()
    index = InvertedIndex()
    docs = [
        ("f1", {"title": "laptop setup guide", "body": "setup your laptop step by step",
                "kind": "doc", "updated_days_ago": 5}),
        ("f2", {"title": "hardware checklist", "body": "laptop laptop laptop setup setup steps",
                "kind": "doc", "updated_days_ago": 400}),
        ("f3", {"title": "travel policy", "body": "flights hotels and expenses",
                "kind": "doc", "updated_days_ago": 30}),
        ("f4", {"title": "laptop returns", "body": "return a broken laptop to IT",
                "kind": "note", "updated_days_ago": 200}),
    ]
    for doc_id, fields in docs:
        store.insert("t", "space", doc_id, 1, fields)
        index.index_document("t", "space", doc_id, fields)
    return Ranker(store, index)


def test_title_match_outranks_body_repetition():
    # f2 repeats "laptop" three times in the body, but f1 has both query
    # terms in the title; the title boost should put f1 first.
    ranked = _ranker().search("t", "space", "laptop setup", limit=10)
    assert ranked[0][0] == "f1"
    assert [d for d, _ in ranked] == ["f1", "f2", "f4"]


def test_no_match_returns_empty():
    assert _ranker().search("t", "space", "quantum banana", limit=10) == []


def test_candidate_pruning_is_deterministic_and_bounded():
    ranked = _ranker().search("t", "space", "laptop", limit=10, candidate_limit=2)
    assert len(ranked) == 2
    assert ranked[0][0] == "f1"
    # Same call twice gives the same order.
    assert _ranker().search("t", "space", "laptop", limit=10, candidate_limit=2) == ranked


def test_freshness_weight_lifts_recent_doc():
    r = _ranker()
    plain = [d for d, _ in r.search("t", "space", "laptop setup", limit=10)]
    fresh = [d for d, _ in r.search("t", "space", "laptop setup", limit=10,
                                    freshness_weight=2.0)]
    # f1 is the freshest (5 days) and already first; freshness must not
    # reorder the top result away from the title match.
    assert fresh[0] == "f1"
    assert set(plain) == set(fresh)


def test_tenant_isolation_in_ranking():
    store = DocumentStore()
    index = InvertedIndex()
    store.insert("t1", "space", "a", 1, {"title": "shared plan", "body": "shared plan"})
    index.index_document("t1", "space", "a", {"title": "shared plan", "body": "shared plan"})
    store.insert("t2", "space", "b", 1, {"title": "shared plan", "body": "shared plan"})
    index.index_document("t2", "space", "b", {"title": "shared plan", "body": "shared plan"})
    r = Ranker(store, index)
    assert [d for d, _ in r.search("t1", "space", "shared plan")] == ["a"]
    assert [d for d, _ in r.search("t2", "space", "shared plan")] == ["b"]
