"""Tests for knowledge-graph queries (metadata_platform/knowledge_graph.py)."""
import pytest

from metadata_platform.knowledge_graph import KnowledgeGraph
from metadata_platform.lineage import LineageGraph


def _graph():
    graph = LineageGraph()
    for node_id, kind in (("contract.csv", "file"), ("extract-job", "job"),
                          ("report.pdf", "file"), ("dashboard", "file")):
        graph.add_node(node_id, kind)
    graph.add_edge("contract.csv", "extract-job")
    graph.add_edge("extract-job", "report.pdf")
    graph.add_edge("report.pdf", "dashboard")
    return KnowledgeGraph(graph)


def test_neighbors_both_directions():
    neighbours = _graph().neighbors("extract-job")
    assert ("contract.csv", "upstream", "derived_from") in neighbours
    assert ("report.pdf", "downstream", "derived_from") in neighbours
    assert len(neighbours) == 2


def test_neighbors_of_leaf_is_only_upstream():
    assert _graph().neighbors("dashboard") == [
        ("report.pdf", "upstream", "derived_from")
    ]


def test_neighbors_unknown_node_raises():
    with pytest.raises(KeyError):
        _graph().neighbors("missing.csv")


def test_shortest_path():
    assert _graph().shortest_path("contract.csv", "dashboard") == [
        "contract.csv", "extract-job", "report.pdf", "dashboard",
    ]


def test_shortest_path_same_node():
    assert _graph().shortest_path("report.pdf", "report.pdf") == ["report.pdf"]


def test_shortest_path_unreachable_is_none():
    assert _graph().shortest_path("dashboard", "contract.csv") is None


def test_impact_set_is_transitive_downstream():
    assert _graph().impact_set("contract.csv") == [
        "extract-job", "report.pdf", "dashboard",
    ]


def test_impact_set_of_leaf_is_empty():
    assert _graph().impact_set("dashboard") == []
