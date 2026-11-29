"""Tests for Prometheus metrics export and alert rules."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cluster_readiness import (  # noqa: E402
    ClusterSnapshot,
    GpuState,
    NodeState,
    SchedulerState,
    evaluate_alerts,
    export_prometheus_metrics,
)
from cluster_readiness.telemetry import (  # noqa: E402
    DiskSpaceRule,
    GpuErrorsRule,
    GpuTemperatureRule,
    NodeDownRule,
    SchedulerDownRule,
)


def cluster_with_nodes(nodes):
    return ClusterSnapshot("test", nodes, SchedulerState(responsive=True))


def healthy_node(name="node-01"):
    return NodeState(
        name, "idle", [GpuState(i) for i in range(4)],
        services_up={"slurmd": True},
    )


def test_metrics_include_totals():
    metrics = export_prometheus_metrics(cluster_with_nodes(
        [healthy_node("node-01"), healthy_node("node-02")]))
    assert "cluster_nodes_total 2" in metrics
    assert "cluster_gpus_total 8" in metrics
    assert "cluster_gpus_failed 0" in metrics
    assert "cluster_gpus_available 8" in metrics


def test_metrics_include_per_gpu_temperature():
    metrics = export_prometheus_metrics(cluster_with_nodes([healthy_node()]))
    assert 'node_gpu_temperature_celsius{node="node-01",gpu="0"} 42.0' in metrics


def test_no_alerts_on_healthy_cluster():
    snapshot = cluster_with_nodes([healthy_node()])
    assert evaluate_alerts(snapshot) == []


def test_gpu_temperature_alert_fires():
    node = healthy_node()
    node.gpus[1].temperature_c = 88.0
    alerts = evaluate_alerts(cluster_with_nodes([node]))
    rules = [a.rule for a in alerts]
    assert "GpuTemperatureHigh" in rules
    alert = [a for a in alerts if a.rule == "GpuTemperatureHigh"][0]
    assert alert.severity == "warning"
    assert alert.nodes == ["node-01"]


def test_gpu_errors_alert_is_critical():
    node = healthy_node()
    node.gpus[0] = GpuState(0, healthy=False, error_count=5)
    alerts = evaluate_alerts(cluster_with_nodes([node]))
    alert = [a for a in alerts if a.rule == "GpuErrorsDetected"][0]
    assert alert.severity == "critical"


def test_disk_space_alert_fires():
    node = healthy_node()
    node.disk_free_pct = 9.0
    alerts = evaluate_alerts(cluster_with_nodes([node]))
    assert any(a.rule == "NodeDiskSpaceLow" for a in alerts)


def test_node_down_alert_fires():
    node = healthy_node()
    node.state = "down"
    alerts = evaluate_alerts(cluster_with_nodes([node]))
    assert any(a.rule == "NodeDown" for a in alerts)


def test_stale_heartbeat_triggers_node_down_alert():
    node = healthy_node()
    node.last_heartbeat_seconds_ago = 180.0
    alerts = evaluate_alerts(cluster_with_nodes([node]))
    assert any(a.rule == "NodeDown" for a in alerts)


def test_scheduler_alert_fires_when_unresponsive():
    snapshot = cluster_with_nodes([healthy_node()])
    snapshot.scheduler.responsive = False
    alerts = evaluate_alerts(snapshot)
    assert any(a.rule == "SchedulerUnresponsive" for a in alerts)


def test_individual_rules_return_none_when_healthy():
    snapshot = cluster_with_nodes([healthy_node()])
    for rule in (GpuTemperatureRule(), GpuErrorsRule(), DiskSpaceRule(),
                 NodeDownRule(), SchedulerDownRule()):
        assert rule.evaluate(snapshot) is None
