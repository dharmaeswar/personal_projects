import pytest

from metadata_platform.lineage import LineageGraph


def _graph():
    g = LineageGraph()
    g.add_node("file_a", "file")
    g.add_node("job_extract", "job")
    g.add_node("report_q1", "dataset")
    g.add_node("file_b", "file")
    g.add_edge("file_a", "job_extract")
    g.add_edge("job_extract", "report_q1")
    g.add_edge("file_b", "job_extract")
    return g


def test_upstream_walks_backwards():
    g = _graph()
    upstream = [n for n, _, _ in g.upstream("report_q1")]
    assert upstream == ["job_extract", "file_a", "file_b"]


def test_downstream_is_change_impact():
    g = _graph()
    downstream = [n for n, _, _ in g.downstream("file_a")]
    assert downstream == ["job_extract", "report_q1"]


def test_depth_limit_stops_walk():
    g = _graph()
    upstream = [n for n, _, _ in g.upstream("report_q1", max_depth=1)]
    assert upstream == ["job_extract"]


def test_cycle_edge_refused():
    g = _graph()
    with pytest.raises(ValueError):
        g.add_edge("report_q1", "file_a")


def test_self_edge_refused():
    g = LineageGraph()
    g.add_node("x", "file")
    with pytest.raises(ValueError):
        g.add_edge("x", "x")


def test_edge_needs_existing_nodes():
    g = LineageGraph()
    g.add_node("x", "file")
    with pytest.raises(KeyError):
        g.add_edge("x", "ghost")


def test_duplicate_node_refused():
    g = LineageGraph()
    g.add_node("x", "file")
    with pytest.raises(ValueError):
        g.add_node("x", "file")


def test_unknown_node_lookup_raises():
    g = _graph()
    with pytest.raises(KeyError):
        g.upstream("ghost")
