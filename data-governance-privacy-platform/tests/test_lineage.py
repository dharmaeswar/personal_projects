"""Tests for data lineage: tracing, impact analysis, cycles."""

import pytest

from governance.lineage import LineageGraph


def _graph():
    graph = LineageGraph()
    graph.add_edge("members.ssn", "loan_applications.ssn",
                   "ingest_members", "copy")
    graph.add_edge("loan_applications.ssn", "reporting_mart.ssn_hash",
                   "build_mart", "hash")
    graph.add_edge("loan_applications.credit_score",
                   "reporting_mart.avg_credit_score",
                   "build_mart", "aggregate avg by state")
    graph.add_edge("transactions.amount", "reporting_mart.total_volume",
                   "build_mart", "aggregate sum")
    return graph


def test_self_edge_rejected():
    graph = LineageGraph()
    with pytest.raises(ValueError):
        graph.add_edge("members.ssn", "members.ssn", "job")


def test_duplicate_edge_registered_once():
    graph = LineageGraph()
    graph.add_edge("a.x", "b.y", "job")
    graph.add_edge("a.x", "b.y", "job")
    assert len(graph.edges) == 1


def test_upstream_of_mart_column():
    graph = _graph()
    assert graph.upstream_of("reporting_mart.ssn_hash") == [
        "loan_applications.ssn", "members.ssn"]


def test_downstream_of_source_column():
    graph = _graph()
    assert graph.downstream_of("members.ssn") == [
        "loan_applications.ssn", "reporting_mart.ssn_hash"]


def test_upstream_of_source_is_empty():
    assert _graph().upstream_of("members.ssn") == []


def test_downstream_of_leaf_is_empty():
    assert _graph().downstream_of("reporting_mart.total_volume") == []


def test_path_follows_shortest_route():
    graph = _graph()
    assert graph.path("members.ssn", "reporting_mart.ssn_hash") == [
        "members.ssn", "loan_applications.ssn", "reporting_mart.ssn_hash"]


def test_path_missing_returns_empty():
    graph = _graph()
    assert graph.path("reporting_mart.ssn_hash", "members.ssn") == []


def test_path_to_self():
    graph = _graph()
    assert graph.path("members.ssn", "members.ssn") == ["members.ssn"]


def test_jobs_between():
    graph = _graph()
    assert graph.jobs_between("members.ssn", "reporting_mart.ssn_hash") == [
        "ingest_members", "build_mart"]


def test_impact_flags_restricted_downstream():
    graph = _graph()
    impact = graph.impact("members.ssn",
                          ["loan_applications.ssn", "members.ssn"])
    assert impact["downstream_nodes"] == [
        "loan_applications.ssn", "reporting_mart.ssn_hash"]
    assert impact["downstream_datasets"] == [
        "loan_applications", "reporting_mart"]
    assert impact["affected_jobs"] == ["build_mart", "ingest_members"]
    assert impact["restricted_downstream"] == ["loan_applications.ssn"]
    assert impact["needs_steward_review"] is True


def test_impact_clean_when_no_restricted_downstream():
    graph = _graph()
    impact = graph.impact("transactions.amount", ["members.ssn"])
    assert impact["restricted_downstream"] == []
    assert impact["needs_steward_review"] is False


def test_has_cycle_false_for_dag():
    assert _graph().has_cycle() is False


def test_has_cycle_true_when_edge_closes_loop():
    graph = _graph()
    graph.add_edge("reporting_mart.ssn_hash", "members.ssn",
                   "backfill", "copy")
    assert graph.has_cycle() is True


def test_nodes_sorted():
    graph = _graph()
    assert graph.nodes() == sorted(graph.nodes())
    assert "members.ssn" in graph.nodes()
