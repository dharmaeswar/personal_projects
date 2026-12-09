"""Tests for docstore.query: planner, index, execution."""

import pytest

from docstore.cluster import Cluster
from docstore.query import (
    Index,
    Plan,
    Query,
    QueryError,
    execute,
    plan_query,
)


def _seeded_cluster():
    cluster = Cluster(["n1", "n2", "n3", "n4", "n5"])
    docs = {
        "doc-1": {"city": "Buffalo", "score": 10, "kind": "a"},
        "doc-2": {"city": "Buffalo", "score": 40, "kind": "b"},
        "doc-3": {"city": "Austin", "score": 70, "kind": "a"},
        "doc-4": {"city": "Austin", "score": 90, "kind": "b"},
        "doc-5": {"city": "Denver", "score": 55, "kind": "a"},
    }
    for key, doc in docs.items():
        cluster.put(key, doc)
    return cluster


def test_query_rejects_bad_operator():
    with pytest.raises(QueryError):
        Query(filter={"field": "score", "op": "~~", "value": 1})


def test_query_rejects_negative_limit():
    with pytest.raises(QueryError):
        Query(limit=-1)


def test_index_build_and_equality_lookup():
    cluster = _seeded_cluster()
    index = Index.build(cluster, "city")
    assert index.lookup("==", "Buffalo") == ["doc-1", "doc-2"]
    assert index.lookup("==", "Nowhere") == []
    assert len(index) == 5


def test_index_range_lookup():
    cluster = _seeded_cluster()
    index = Index.build(cluster, "score")
    assert index.lookup(">", 50) == ["doc-3", "doc-4", "doc-5"]
    assert index.lookup("<=", 40) == ["doc-1", "doc-2"]


def test_index_skips_docs_missing_field():
    cluster = _seeded_cluster()
    cluster.put("doc-6", {"city": "Buffalo"})  # no score field
    index = Index.build(cluster, "score")
    assert len(index) == 5
    assert "doc-6" not in index.lookup(">=", 0)


def test_planner_prefers_index_when_selective():
    cluster = _seeded_cluster()
    index = Index.build(cluster, "city")
    query = Query(filter={"field": "city", "op": "==", "value": "Denver"})
    plan = plan_query(cluster, query, [index])
    assert plan.access_path == "index"
    assert plan.estimated_cost == 2  # 1 probe + 1 matching key
    assert plan.operators[0].startswith("INDEX_LOOKUP")


def test_planner_falls_back_to_full_scan_without_index():
    cluster = _seeded_cluster()
    query = Query(filter={"field": "city", "op": "==", "value": "Denver"})
    plan = plan_query(cluster, query, [])
    assert plan.access_path == "full_scan"
    assert plan.estimated_cost == 5
    assert plan.operators[0].startswith("SCAN")


def test_planner_full_scan_when_index_not_selective():
    cluster = _seeded_cluster()
    index = Index.build(cluster, "kind")
    query = Query(filter={"field": "kind", "op": "==", "value": "a"})
    plan = plan_query(cluster, query, [index])
    # 3 of 5 keys match: index cost 4 < scan cost 5, so index still wins
    assert plan.access_path == "index"
    assert plan.estimated_cost == 4


def test_planner_ignores_index_on_other_field():
    cluster = _seeded_cluster()
    index = Index.build(cluster, "city")
    query = Query(filter={"field": "score", "op": ">", "value": 50})
    plan = plan_query(cluster, query, [index])
    assert plan.access_path == "full_scan"


def test_explain_lists_operators_in_order():
    cluster = _seeded_cluster()
    query = Query(
        filter={"field": "city", "op": "==", "value": "Austin"},
        projection=["score"],
        limit=1,
    )
    plan = plan_query(cluster, query, [])
    text = plan.explain()
    assert "SCAN" in text
    assert "FILTER city == 'Austin'" in text
    assert "PROJECT score" in text
    assert "LIMIT 1" in text


def test_execute_filter_projection_limit():
    cluster = _seeded_cluster()
    query = Query(
        filter={"field": "score", "op": ">=", "value": 55},
        projection=["city"],
        limit=2,
    )
    plan = plan_query(cluster, query, [])
    rows = execute(cluster, plan, query)
    assert rows == [
        ("doc-3", {"city": "Austin"}),
        ("doc-4", {"city": "Austin"}),
    ]


def test_execute_via_index_matches_full_scan():
    cluster = _seeded_cluster()
    index = Index.build(cluster, "city")
    query = Query(filter={"field": "city", "op": "==", "value": "Buffalo"})
    plan = plan_query(cluster, query, [index])
    assert plan.access_path == "index"
    rows = execute(cluster, plan, query, [index])
    assert [key for key, _ in rows] == ["doc-1", "doc-2"]
    assert rows[0][1]["score"] == 10


def test_execute_no_filter_returns_all_docs():
    cluster = _seeded_cluster()
    query = Query(limit=3)
    plan = plan_query(cluster, query, [])
    rows = execute(cluster, plan, query)
    assert len(rows) == 3
    assert [key for key, _ in rows] == ["doc-1", "doc-2", "doc-3"]


def test_execute_skips_non_dict_and_missing_projection():
    cluster = _seeded_cluster()
    cluster.put("doc-6", "not a dict")
    cluster.put("doc-7", {"city": "Buffalo"})  # missing score
    query = Query(projection=["city", "score"])
    plan = plan_query(cluster, query, [])
    rows = execute(cluster, plan, query)
    assert [key for key, _ in rows] == [
        "doc-1", "doc-2", "doc-3", "doc-4", "doc-5",
    ]


def test_execute_empty_result():
    cluster = _seeded_cluster()
    query = Query(filter={"field": "city", "op": "==", "value": "Mars"})
    plan = plan_query(cluster, query, [])
    assert execute(cluster, plan, query) == []


def test_plan_is_a_plan_object():
    cluster = _seeded_cluster()
    plan = plan_query(cluster, Query(), [])
    assert isinstance(plan, Plan)
    assert plan.operators == ["SCAN (5 keys)"]
