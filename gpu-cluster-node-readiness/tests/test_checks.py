"""Tests for readiness checks."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cluster_readiness import (  # noqa: E402
    ClusterSnapshot,
    GpuState,
    NodeState,
    SchedulerState,
    check_cluster_services,
    check_gpu_availability,
    check_node_readiness,
    check_scheduler_health,
    cluster_verdict,
    run_readiness_checks,
)


def healthy_node(name="node-01"):
    return NodeState(
        name, "idle",
        [GpuState(i) for i in range(8)],
        services_up={"slurmd": True, "node_exporter": True},
    )


def healthy_cluster():
    return ClusterSnapshot(
        "test-cluster", [healthy_node("node-01"), healthy_node("node-02")],
        SchedulerState(responsive=True),
    )


def test_healthy_node_passes():
    result = check_node_readiness(healthy_node())
    assert result.verdict == "pass"


def test_down_node_fails():
    node = healthy_node()
    node.state = "down"
    assert check_node_readiness(node).verdict == "fail"


def test_stale_heartbeat_fails():
    node = healthy_node()
    node.last_heartbeat_seconds_ago = 300.0
    assert check_node_readiness(node).verdict == "fail"


def test_failed_gpu_fails_node():
    node = healthy_node()
    node.gpus[3] = GpuState(3, healthy=False, error_count=2)
    result = check_node_readiness(node)
    assert result.verdict == "fail"
    assert "GPU" in result.detail


def test_drained_node_warns_not_fails():
    node = healthy_node()
    node.state = "drained"
    assert check_node_readiness(node).verdict == "warn"


def test_low_disk_warns():
    node = healthy_node()
    node.disk_free_pct = 5.0
    assert check_node_readiness(node).verdict == "warn"


def test_down_service_warns():
    node = healthy_node()
    node.services_up["node_exporter"] = False
    result = check_node_readiness(node)
    assert result.verdict == "warn"
    assert "node_exporter" in result.detail


def test_scheduler_unresponsive_fails():
    snapshot = healthy_cluster()
    snapshot.scheduler.responsive = False
    assert check_scheduler_health(snapshot).verdict == "fail"


def test_scheduler_slow_warns():
    snapshot = healthy_cluster()
    snapshot.scheduler.last_response_ms = 2500.0
    assert check_scheduler_health(snapshot).verdict == "warn"


def test_gpu_availability_passes_when_healthy():
    assert check_gpu_availability(healthy_cluster()).verdict == "pass"


def test_gpu_availability_warns_on_failed_gpu():
    snapshot = healthy_cluster()
    snapshot.nodes[0].gpus[0] = GpuState(0, healthy=False, error_count=1)
    result = check_gpu_availability(snapshot)
    assert result.verdict == "warn"
    assert "1 of 16 GPUs failed" in result.detail


def test_zero_gpus_fails():
    snapshot = ClusterSnapshot("empty", [NodeState("node-01", "idle", [])])
    assert check_gpu_availability(snapshot).verdict == "fail"


def test_cluster_services_pass_when_all_up():
    assert check_cluster_services(healthy_cluster()).verdict == "pass"


def test_cluster_services_warns_on_down_service():
    snapshot = healthy_cluster()
    snapshot.nodes[1].services_up["slurmd"] = False
    result = check_cluster_services(snapshot)
    assert result.verdict == "warn"
    assert "node-02:slurmd" in result.detail


def test_full_run_verdict_pass_on_healthy_cluster():
    results = run_readiness_checks(healthy_cluster())
    assert cluster_verdict(results) == "pass"


def test_full_run_verdict_fail_when_a_node_is_down():
    snapshot = healthy_cluster()
    snapshot.nodes[1].state = "down"
    results = run_readiness_checks(snapshot)
    assert cluster_verdict(results) == "fail"


def test_available_gpus_excludes_down_and_failed():
    snapshot = healthy_cluster()
    snapshot.nodes[0].gpus[0] = GpuState(0, healthy=False, error_count=1)
    snapshot.nodes[1].state = "down"
    assert snapshot.available_gpus == 7
