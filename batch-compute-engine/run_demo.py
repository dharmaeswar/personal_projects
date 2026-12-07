"""Demo: three tenants share a 3-node fleet; a node dies mid-run and its
tasks are rescheduled without cascading; an AV2O-style simulation suite
runs virtual-vehicle integration tests through the same engine. Then a
4-GPU burst job arrives that fits on no existing node, the autoscaler
provisions a node for it, and the empty node is consolidated away once
it has sat idle past its TTL; queue-wait and placement SLOs are reported.
"""
import json

from batch_engine.autoscaler import Autoscaler
from batch_engine.engine import Engine
from batch_engine.monitoring import check_alerts, render_metrics
from batch_engine.scheduler import Node
from batch_engine.sdk import BatchSDK
from batch_engine.simtest import Scenario, SimulationSuite
from batch_engine.slo import SLOTracker


def main() -> None:
    nodes = [
        Node("node-a", cpu_total=8, mem_total_gb=32, gpu_total=2),
        Node("node-b", cpu_total=8, mem_total_gb=32, gpu_total=2),
        Node("node-c", cpu_total=4, mem_total_gb=16, gpu_total=0),
    ]
    engine = Engine(
        nodes,
        autoscaler=Autoscaler(idle_ttl_ticks=5),
        slo=SLOTracker(),
    )
    sdk = BatchSDK(engine)

    # Three tenants, bursty heterogeneous workloads.
    jobs = [
        ("perception-etl", "perception", 2, 8, 1, 7, 3),
        ("perception-etl-2", "perception", 2, 8, 0, 7, 2),
        ("sim-scenario-batch", "simulation", 4, 16, 0, 6, 4),
        ("sim-replay", "simulation", 2, 8, 0, 6, 3),
        ("ml-train-run", "ml-training", 4, 16, 2, 8, 5),
        ("ml-eval", "ml-training", 1, 4, 0, 5, 2),
    ]
    for name, tenant, cpu, mem, gpu, prio, dur in jobs:
        sdk.submit_job(name, tenant, cpu=cpu, mem_gb=mem, gpu=gpu,
                       priority=prio, duration_ticks=dur)

    for _ in range(3):
        engine.tick()
    print(f"After 3 ticks: {engine.counts_by_state()}")

    # A node dies mid-run: only its tasks are affected and rescheduled.
    affected = engine.fail_node("node-b")
    print(f"node-b failed; {len(affected)} task(s) rescheduled: "
          f"{[t.name for t in affected]}")

    suite = SimulationSuite("av2o-nightly", "simulation", [
        Scenario("highway-merge", "veh-001", "planner-service", duration_ticks=2),
        Scenario("urban-intersection", "veh-002", "perception-service", duration_ticks=3),
        Scenario("depot-docking", "veh-003", "controls-service", duration_ticks=2),
    ])
    suite.deploy(sdk)
    results = suite.run(sdk)
    for r in results:
        print(f"  {r.scenario} ({r.vehicle_id} vs {r.service}): "
              f"{r.state} in {r.ticks_used} ticks — {'PASS' if r.passed else 'FAIL'}")

    # A 4-GPU burst job fits on no node in the fleet (max 2 GPUs each):
    # the autoscaler provisions a node for it instead of stranding the job.
    burst_id = sdk.submit_job("gpu-burst", "ml-training", cpu=8, mem_gb=32,
                              gpu=4, priority=8, duration_ticks=2)
    burst = sdk.wait(burst_id, max_ticks=20)
    print(f"Burst job {burst.name}: {burst.state.value}; "
          f"nodes provisioned: {engine.autoscaler.nodes_provisioned}; "
          f"fleet now: {sorted(engine.cluster.nodes)}")

    # Drain any remaining work.
    for _ in range(30):
        if not [t for t in engine.tasks.values() if not t.is_terminal]:
            break
        engine.tick()

    # Let the empty provisioned node sit idle past its TTL: consolidation
    # removes it, leaving the static 3-node fleet intact.
    for _ in range(8):
        engine.tick()
    print(f"After consolidation: nodes removed: "
          f"{engine.autoscaler.nodes_removed}; "
          f"fleet now: {sorted(engine.cluster.nodes)}")

    print(f"Final counts: {engine.counts_by_state()}")
    print(f"Preemptions: {engine.preemptions}, node failures: {engine.node_failures}")
    print("SLOs:", engine.slo.evaluate())
    print("Alerts:", check_alerts(engine) or "none")
    print("--- metrics ---")
    print(render_metrics(engine))

    report = {
        "final_counts": engine.counts_by_state(),
        "preemptions": engine.preemptions,
        "node_failures": engine.node_failures,
        "nodes_provisioned": engine.autoscaler.nodes_provisioned,
        "nodes_removed": engine.autoscaler.nodes_removed,
        "final_nodes": sorted(engine.cluster.nodes),
        "slo": engine.slo.evaluate(),
        "sim_suite": suite.summary(results),
        "sim_results": [
            {"scenario": r.scenario, "state": r.state, "passed": r.passed}
            for r in results
        ],
        "alerts": check_alerts(engine),
    }
    with open("batch_demo_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print("Wrote batch_demo_report.json")


if __name__ == "__main__":
    main()
