"""Tests for fault diagnosis (infrastructure vs workload)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cluster_readiness import (  # noqa: E402
    ClusterSnapshot,
    GpuState,
    NodeState,
    SchedulerState,
    diagnose_failure,
    render_runbook,
    run_readiness_checks,
)


def healthy_node(name="node-01"):
    return NodeState(
        name, "idle", [GpuState(i) for i in range(4)],
        services_up={"slurmd": True},
    )


def healthy_cluster():
    return ClusterSnapshot(
        "test", [healthy_node("node-01"), healthy_node("node-02")],
        SchedulerState(responsive=True),
    )


def test_down_node_diagnosed_as_infrastructure():
    snapshot = healthy_cluster()
    snapshot.nodes[1].state = "down"
    results = run_readiness_checks(snapshot)
    diagnosis = diagnose_failure(snapshot, results, job_failed=True)
    assert diagnosis.category == "infrastructure"
    assert any(a.owner == "infra team" for a in diagnosis.actions)
    assert any("node-02" in a.action for a in diagnosis.actions)


def test_scheduler_down_diagnosed_as_infrastructure():
    snapshot = healthy_cluster()
    snapshot.scheduler.responsive = False
    results = run_readiness_checks(snapshot)
    diagnosis = diagnose_failure(snapshot, results, job_failed=True)
    assert diagnosis.category == "infrastructure"
    assert any(a.owner == "scheduler admin" for a in diagnosis.actions)


def test_failed_job_with_healthy_cluster_is_workload():
    snapshot = healthy_cluster()
    results = run_readiness_checks(snapshot)
    diagnosis = diagnose_failure(
        snapshot, results, job_failed=True,
        job_error_message="CUDA out of memory in the training script",
    )
    assert diagnosis.category == "workload"
    assert "CUDA out of memory" in diagnosis.summary
    assert any(a.owner == "workload owner" for a in diagnosis.actions)


def test_failed_job_without_error_message_is_unclear():
    snapshot = healthy_cluster()
    results = run_readiness_checks(snapshot)
    diagnosis = diagnose_failure(snapshot, results, job_failed=True)
    assert diagnosis.category == "unclear"


def test_no_failure_has_no_actions():
    snapshot = healthy_cluster()
    results = run_readiness_checks(snapshot)
    diagnosis = diagnose_failure(snapshot, results, job_failed=False)
    assert diagnosis.category == "unclear"
    assert diagnosis.actions == []


def test_runbook_renders_category_summary_and_actions():
    snapshot = healthy_cluster()
    snapshot.nodes[0].state = "down"
    results = run_readiness_checks(snapshot)
    diagnosis = diagnose_failure(snapshot, results, job_failed=True)
    text = render_runbook(diagnosis)
    assert "Diagnosis: infrastructure" in text
    assert "node-01" in text
    assert "[now]" in text
