import os

import pytest

from qe_triage.vector_store import VectorStore


def _store():
    store = VectorStore()
    store.add("d1", "connection pool timeout parallel tests", {"title": "pool"})
    store.add("d2", "timezone date assertion midnight utc", {"title": "dates"})
    store.add("d3", "missing environment variable search api key", {"title": "env"})
    return store


def test_search_returns_closest_doc_first():
    store = _store()
    hits = store.search("connection pool timeout in parallel suite")
    assert hits[0][0] == "d1"
    assert hits[0][1] > 0.0
    assert hits[0][2]["title"] == "pool"


def test_search_top_k_limits_results():
    store = _store()
    assert len(store.search("tests", top_k=1)) == 1
    # "tests" appears in only one doc, so top_k=10 still returns one hit.
    assert len(store.search("tests", top_k=10)) == 1
    assert len(store.search("connection pool timeout", top_k=10)) >= 1


def test_search_unrelated_query_returns_empty():
    store = _store()
    assert store.search("zebra quantum giraffe") == []


def test_search_rejects_non_positive_top_k():
    with pytest.raises(ValueError):
        _store().search("pool", top_k=0)


def test_add_overwrites_same_id():
    store = _store()
    store.add("d1", "timezone date assertion midnight utc", {"title": "dates now"})
    hits = store.search("timezone date assertion midnight")
    assert hits[0][0] == "d1"
    assert store.get("d1")["title"] == "dates now"
    assert len(store) == 3


def test_get_missing_returns_none_and_add_rejects_empty_id():
    store = _store()
    assert store.get("nope") is None
    with pytest.raises(ValueError):
        store.add("", "text")


def test_save_and_load_round_trip(tmp_path):
    store = _store()
    path = os.path.join(str(tmp_path), "store.json")
    store.save(path)
    loaded = VectorStore.load(path)
    assert len(loaded) == 3
    hits = loaded.search("missing environment variable search")
    assert hits[0][0] == "d3"


def test_add_many_returns_ids():
    store = VectorStore()
    ids = store.add_many([("a", "alpha beta", {}), ("b", "gamma delta", {})])
    assert ids == ["a", "b"]
    assert len(store) == 2
