"""Tests for break-fix remediation and observability."""

from fleet_lifecycle.node import FleetNode, LifecycleState
from fleet_lifecycle.remediation import RemediationEngine
from fleet_lifecycle.telemetry import evaluate_alerts, render_prometheus_metrics


def _node(**kwargs):
    defaults = dict(
        node_id="n1", hostname="n1", site="us-west-1",
        state=LifecycleState.IN_SERVICE, heartbeat_age_s=10, disk_free_gb=500.0,
    )
    defaults.update(kwargs)
    return FleetNode(**defaults)


def test_gpu_error_plan_and_apply():
    engine = RemediationEngine()
    node = _node(gpu_errors=4)
    plan = engine.diagnose(node)
    assert "GPU reporting" in plan.fault
    assert plan.escalate_to_quarantine
    assert plan.steps
    engine.apply(node, plan)
    assert node.gpu_errors == 0
    assert node.healthy


def test_disk_plan_and_apply():
    engine = RemediationEngine()
    node = _node(disk_free_gb=8.0)
    plan = engine.diagnose(node)
    assert "disk free space" in plan.fault
    engine.apply(node, plan)
    assert node.disk_free_gb == 120.0
    assert node.healthy


def test_services_down_plan_and_apply():
    engine = RemediationEngine()
    node = _node(services_down=["slurmd", "node-exporter"])
    plan = engine.diagnose(node)
    assert "services down" in plan.fault
    engine.apply(node, plan)
    assert node.services_down == []
    assert node.healthy


def test_stale_heartbeat_plan_and_apply():
    engine = RemediationEngine()
    node = _node(heartbeat_age_s=900)
    plan = engine.diagnose(node)
    assert "unreachable" in plan.fault
    engine.apply(node, plan)
    assert node.heartbeat_age_s == 5
    assert node.healthy


def test_healthy_node_has_empty_plan():
    engine = RemediationEngine()
    node = _node()
    plan = engine.diagnose(node)
    assert plan.fault == "no fault detected"
    assert plan.steps == []


def test_alerts_fire_for_each_fault():
    nodes = [
        _node(node_id="hot", gpu_temp_c=91.0),
        _node(node_id="err", gpu_errors=2),
        _node(node_id="gone", heartbeat_age_s=600),
        _node(node_id="full", disk_free_gb=5.0),
        _node(node_id="ok"),
    ]
    alerts = evaluate_alerts(nodes)
    by_alert = {a["alert"] for a in alerts}
    assert by_alert == {
        "GpuTemperatureHigh", "GpuErrorsDetected", "NodeHeartbeatStale", "NodeDiskLow",
    }
    assert all(a["node"] != "ok" for a in alerts)


def test_prometheus_metrics_include_states_and_nodes():
    nodes = [_node(node_id="a"), _node(node_id="b", state=LifecycleState.DRAINING)]
    text = render_prometheus_metrics(nodes)
    assert 'fleet_nodes_total{state="in_service"} 1' in text
    assert 'fleet_nodes_total{state="draining"} 1' in text
    assert 'fleet_node_gpu_errors_total{node="a"} 0' in text
