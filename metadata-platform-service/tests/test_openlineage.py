"""Tests for the OpenLineage export (metadata_platform/openlineage.py)."""
import json

from metadata_platform.lineage import LineageGraph
from metadata_platform.openlineage import export_events, export_json

NAMESPACE = "td-bank://metadata-platform"


def _graph():
    graph = LineageGraph()
    graph.add_node("contract.csv", "file")
    graph.add_node("extract-job", "job")
    graph.add_node("report.pdf", "file")
    graph.add_edge("contract.csv", "extract-job")
    graph.add_edge("extract-job", "report.pdf")
    return graph


def test_one_event_per_edge():
    events = export_events(_graph(), NAMESPACE)
    assert len(events) == 2
    pairs = {(e["inputs"][0]["name"], e["outputs"][0]["name"]) for e in events}
    assert pairs == {("contract.csv", "extract-job"), ("extract-job", "report.pdf")}


def test_event_shape():
    event = export_events(_graph(), NAMESPACE)[0]
    assert event["eventType"] == "COMPLETE"
    assert event["job"]["namespace"] == NAMESPACE
    assert event["job"]["name"] == "extract-job"
    assert event["run"]["runId"]
    assert event["producer"].startswith("https://github.com/dharmaeswar/")
    assert event["schemaURL"].startswith("https://openlineage.io/spec/")


def test_same_edge_exports_same_run_id():
    first = export_events(_graph(), NAMESPACE)
    second = export_events(_graph(), NAMESPACE)
    assert [e["run"]["runId"] for e in first] == [e["run"]["runId"] for e in second]


def test_export_json_is_one_event_per_line():
    lines = export_json(_graph(), NAMESPACE).strip().split("\n")
    assert len(lines) == 2
    for line in lines:
        assert json.loads(line)["eventType"] == "COMPLETE"


def test_empty_graph_exports_nothing():
    assert export_events(LineageGraph(), NAMESPACE) == []
