"""Demo: run pre-validation readiness checks on a synthetic 8-node cluster.

Builds a small cluster with a mix of healthy and faulty nodes (one node
down, one GPU reporting errors, one node low on disk, one node drained for
maintenance), runs the readiness checks, exports Prometheus metrics,
evaluates alert rules, and diagnoses the failure. Writes the full report
to readiness_demo_report.json next to this script.

All data is synthetic. Nothing here talks to a real cluster, scheduler,
or GPU.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cluster_readiness import (  # noqa: E402
    ClusterSnapshot,
    GpuState,
    NodeState,
    SchedulerState,
    blocking_reasons,
    cluster_verdict,
    diagnose_failure,
    evaluate_alerts,
    export_prometheus_metrics,
    render_runbook,
    run_readiness_checks,
)


def healthy_gpus(count: int) -> list[GpuState]:
    return [GpuState(index=i) for i in range(count)]


def build_demo_cluster() -> ClusterSnapshot:
    services = {"slurmd": True, "node_exporter": True, "dcgm": True}
    nodes = [
        NodeState("gpu-node-01", "idle", healthy_gpus(8), services_up=dict(services)),
        NodeState("gpu-node-02", "idle", healthy_gpus(8), services_up=dict(services)),
        NodeState("gpu-node-03", "allocated", healthy_gpus(8), running_jobs=2,
                  cpu_used_pct=62.0, services_up=dict(services)),
        # One GPU reporting errors: node fails readiness, GPU alert fires.
        NodeState("gpu-node-04", "idle",
                  healthy_gpus(7) + [GpuState(7, healthy=False, error_count=3,
                                              temperature_c=91.0)],
                  services_up=dict(services)),
        # Disk nearly full: warning, disk alert fires.
        NodeState("gpu-node-05", "allocated", healthy_gpus(8), running_jobs=1,
                  disk_free_pct=8.0, services_up=dict(services)),
        # Node down with a stale heartbeat: fails readiness, node alert fires.
        NodeState("gpu-node-06", "down", healthy_gpus(8),
                  last_heartbeat_seconds_ago=320.0, services_up=dict(services)),
        # Drained for maintenance: warning, excluded from the ready pool.
        NodeState("gpu-node-07", "drained", healthy_gpus(8),
                  services_up=dict(services)),
        # A service down on an otherwise healthy node: warning.
        NodeState("gpu-node-08", "idle", healthy_gpus(8),
                  services_up={"slurmd": True, "node_exporter": False,
                               "dcgm": True}),
    ]
    scheduler = SchedulerState(
        responsive=True, queue_depth=4, pending_jobs=4, running_jobs=3,
        down_nodes_reported=1, drained_nodes_reported=1,
        last_response_ms=18.0,
    )
    return ClusterSnapshot("demo-ai-cluster", nodes, scheduler)


def main() -> int:
    snapshot = build_demo_cluster()
    results = run_readiness_checks(snapshot)
    verdict = cluster_verdict(results)
    alerts = evaluate_alerts(snapshot)
    metrics = export_prometheus_metrics(snapshot)
    diagnosis = diagnose_failure(
        snapshot, results, job_failed=True,
        job_error_message="",
    )
    report = {
        "cluster": snapshot.name,
        "nodes": snapshot.node_count,
        "total_gpus": snapshot.total_gpus,
        "failed_gpus": snapshot.failed_gpus,
        "available_gpus": snapshot.available_gpus,
        "verdict": verdict,
        "checks": [
            {"name": r.name, "verdict": r.verdict, "detail": r.detail}
            for r in results
        ],
        "blocking_reasons": blocking_reasons(results),
        "alerts": [
            {"rule": a.rule, "severity": a.severity,
             "summary": a.summary, "nodes": a.nodes}
            for a in alerts
        ],
        "diagnosis": {
            "category": diagnosis.category,
            "summary": diagnosis.summary,
            "actions": [
                {"action": a.action, "owner": a.owner,
                 "priority": a.priority}
                for a in diagnosis.actions
            ],
        },
    }
    out_path = Path(__file__).resolve().parent / "readiness_demo_report.json"
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(f"Cluster: {snapshot.name} — {snapshot.node_count} nodes, "
          f"{snapshot.total_gpus} GPUs, {snapshot.available_gpus} available")
    print(f"Verdict: {verdict.upper()} — validation run is BLOCKED")
    print("Failing checks:")
    for reason in blocking_reasons(results):
        print(f"  - {reason}")
    print(f"Firing alerts: {len(alerts)}")
    for alert in alerts:
        print(f"  - [{alert.severity}] {alert.rule}: {alert.summary}")
    print("Diagnosis:")
    print(render_runbook(diagnosis))
    print(f"Full report: {out_path}")
    print("Prometheus metrics sample:")
    for line in metrics.splitlines()[:8]:
        print(f"  {line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
