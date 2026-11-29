"""Demo: a synthetic 10-node EDA compute fleet going through lifecycle ops.

Builds a small fleet, provisions and enrolls the nodes, runs a staged OS
upgrade with one canary failure, remediates two faulty nodes, and writes a
JSON report plus Prometheus metrics to the project directory.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fleet_lifecycle import (  # noqa: E402
    FleetNode,
    HardwareProfile,
    LifecycleManager,
    RemediationEngine,
    UpgradeRollout,
    evaluate_alerts,
    render_prometheus_metrics,
)


def build_fleet() -> list[FleetNode]:
    nodes = []
    for i in range(1, 11):
        nodes.append(
            FleetNode(
                node_id=f"eda-node-{i:02d}",
                hostname=f"eda-node-{i:02d}.compute.example",
                site="us-west-1" if i <= 5 else "us-east-1",
                hardware=HardwareProfile(
                    gpu_count=8 if i % 2 else 0,
                    gpu_model="H100" if i % 2 else "",
                    cpu_count=64,
                    memory_gb=512,
                    disk_gb=3800,
                    firmware_version="2.4.1",
                    bmc_version="6.1.0",
                ),
                os_version="ubuntu-22.04.3",
                gpu_temp_c=58.0 + i,
                disk_free_gb=900.0,
                heartbeat_age_s=12,
            )
        )
    # Inject two faults for the remediation demo.
    nodes[2].gpu_errors = 4  # eda-node-03: GPU errors
    nodes[6].disk_free_gb = 8.0  # eda-node-07: disk nearly full
    return nodes


def main() -> None:
    nodes = build_fleet()
    manager = LifecycleManager(nodes)
    engine = RemediationEngine()

    for node in nodes:
        manager.provision(node, "ubuntu-22.04.3")
        manager.enroll(node, "slurm")
        manager.activate(node)

    # Staged OS upgrade: canary of 1, then batches of 4. One canary failure.
    rollout = UpgradeRollout(nodes, "ubuntu-24.04.1", canary_size=1, batch_size=4)
    rollout_result = rollout.run(fail_after_upgrade={"eda-node-01"})

    # Remediate the two faulty nodes and return them to service.
    remediated = []
    for node in (nodes[2], nodes[6]):
        manager.drain(node, "automated remediation")
        manager.start_remediation(node, "health signals out of limits")
        plan = engine.diagnose(node)
        engine.apply(node, plan)
        manager.return_to_service(node)
        remediated.append({"node": node.node_id, "fault": plan.fault, "steps": len(plan.steps)})

    alerts = evaluate_alerts(nodes)
    report = {
        "fleet_summary": manager.fleet_summary(),
        "rollout": {
            "target_version": rollout_result.target_version,
            "completed": rollout_result.completed,
            "stopped_reason": rollout_result.stopped_reason,
            "upgraded_total": rollout_result.upgraded_total,
            "failed_total": rollout_result.failed_total,
            "rolled_back_total": rollout_result.rolled_back_total,
            "batches": [
                {
                    "batch_index": b.batch_index,
                    "upgraded": b.upgraded,
                    "failed": b.failed,
                    "rolled_back": b.rolled_back,
                }
                for b in rollout_result.batches
            ],
        },
        "remediated": remediated,
        "alerts_firing": alerts,
        "nodes": [
            {
                "node_id": n.node_id,
                "state": n.state.value,
                "os_version": n.os_version,
                "scheduler_enrolled": n.scheduler_enrolled,
            }
            for n in nodes
        ],
    }
    out = Path(__file__).resolve().parent / "lifecycle_demo_report.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    metrics = Path(__file__).resolve().parent / "fleet_metrics.prom"
    metrics.write_text(render_prometheus_metrics(nodes), encoding="utf-8")
    print(f"fleet: {manager.fleet_summary()}")
    print(
        f"rollout: completed={rollout_result.completed} "
        f"upgraded={rollout_result.upgraded_total} failed={rollout_result.failed_total} "
        f"rolled_back={rollout_result.rolled_back_total}"
    )
    print(f"remediated: {len(remediated)} nodes returned to service")
    print(f"alerts firing: {len(alerts)}")
    print(f"report: {out}")
    print(f"metrics: {metrics}")


if __name__ == "__main__":
    main()
