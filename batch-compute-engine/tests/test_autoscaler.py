"""Autoscaler: Karpenter-style provisioning and consolidation."""
import pytest

from batch_engine.autoscaler import Autoscaler, InstanceType
from batch_engine.cluster import Cluster
from batch_engine.engine import Engine
from batch_engine.scheduler import Node
from batch_engine.sdk import BatchSDK
from batch_engine.slo import SLOTracker
from batch_engine.tasks import Task, TaskState


def _nodes():
    return [
        Node("n1", cpu_total=4, mem_total_gb=16, gpu_total=0),
        Node("n2", cpu_total=4, mem_total_gb=16, gpu_total=0),
    ]


def _task(name, tenant="t", cpu=1, mem=1, gpu=0):
    return Task(tenant=tenant, name=name, cpu=cpu, mem_gb=mem, gpu=gpu)


def test_provisions_cheapest_type_that_fits_gpu_task():
    cluster = Cluster(_nodes())
    scaler = Autoscaler()
    pending = [_task("gpu-job", cpu=8, mem=32, gpu=4)]
    new_nodes = scaler.provision_for_pending(pending, cluster, now_tick=1)
    assert len(new_nodes) == 1
    assert new_nodes[0].cpu_total == 16  # only xlarge has 4 GPUs
    assert new_nodes[0].id in cluster.nodes
    assert scaler.nodes_provisioned == 1


def test_no_provision_when_task_fits_existing_node():
    cluster = Cluster(_nodes())
    scaler = Autoscaler()
    new_nodes = scaler.provision_for_pending([_task("small")], cluster, now_tick=1)
    assert new_nodes == []
    assert scaler.nodes_provisioned == 0


def test_task_bigger_than_every_type_is_never_provisioned():
    cluster = Cluster(_nodes())
    scaler = Autoscaler()
    new_nodes = scaler.provision_for_pending(
        [_task("huge", cpu=99, mem=99, gpu=99)], cluster, now_tick=1
    )
    assert new_nodes == []


def test_two_pending_tasks_share_one_provisioned_node():
    cluster = Cluster(_nodes())
    scaler = Autoscaler()
    pending = [_task("a", cpu=8, mem=32), _task("b", cpu=4, mem=16)]
    new_nodes = scaler.provision_for_pending(pending, cluster, now_tick=1)
    assert len(new_nodes) == 1
    assert new_nodes[0].cpu_total == 8  # cheapest type fitting the larger task


def test_max_nodes_cap_is_respected():
    cluster = Cluster(_nodes())
    scaler = Autoscaler(max_nodes=3)
    pending = [_task(f"job-{i}", cpu=8, mem=32) for i in range(5)]
    new_nodes = scaler.provision_for_pending(pending, cluster, now_tick=1)
    assert len(new_nodes) == 1  # 2 existing + 1 new = cap of 3
    assert len(cluster.nodes) == 3


def test_idle_empty_node_removed_after_ttl():
    cluster = Cluster(_nodes())
    scaler = Autoscaler(idle_ttl_ticks=5)
    scaler.provision_for_pending([_task("gpu-job", cpu=8, mem=32, gpu=4)],
                                 cluster, now_tick=1)
    assert len(cluster.nodes) == 3
    removed = scaler.consolidate(cluster, [], now_tick=3)
    assert removed == []  # TTL not reached
    removed = scaler.consolidate(cluster, [], now_tick=6)
    assert removed == ["auto-001"]
    assert scaler.nodes_removed == 1
    assert len(cluster.nodes) == 2


def test_node_with_running_task_is_never_removed():
    cluster = Cluster(_nodes())
    scaler = Autoscaler(idle_ttl_ticks=0)
    running = _task("run", cpu=1, mem=1)
    running.state = TaskState.RUNNING
    running.node_id = "n1"
    cluster.nodes["n1"].allocate(running)
    removed = scaler.consolidate(cluster, [running], now_tick=10)
    assert "n1" not in removed
    assert "n1" in cluster.nodes


def test_disruption_budget_removes_one_node_per_cycle():
    cluster = Cluster(_nodes())
    scaler = Autoscaler(idle_ttl_ticks=0, max_removals_per_cycle=1)
    # Two bursts that need different shapes: a 2-GPU job provisions a large
    # node, a 4-GPU job then needs a second, xlarge node.
    scaler.provision_for_pending([_task("a", cpu=8, mem=32, gpu=2)],
                                 cluster, now_tick=1)
    scaler.provision_for_pending([_task("b", cpu=8, mem=32, gpu=4)],
                                 cluster, now_tick=1)
    assert len(cluster.nodes) == 4
    removed = scaler.consolidate(cluster, [], now_tick=10)
    assert len(removed) == 1
    removed = scaler.consolidate(cluster, [], now_tick=11)
    assert len(removed) == 1
    assert len(cluster.nodes) == 2


def test_last_node_is_never_removed():
    cluster = Cluster([Node("only", cpu_total=4, mem_total_gb=16)])
    scaler = Autoscaler(idle_ttl_ticks=0)
    scaler.provision_for_pending([_task("gpu-job", cpu=8, mem=32, gpu=4)],
                                 cluster, now_tick=1)
    # Take the static node out of the picture; the provisioned node is now
    # the last one alive and must be kept.
    cluster.remove_node("only")
    removed = scaler.consolidate(cluster, [], now_tick=10)
    assert removed == []
    assert len(cluster.nodes) == 1


def test_static_fleet_is_never_consolidated():
    cluster = Cluster(_nodes())
    scaler = Autoscaler(idle_ttl_ticks=0)
    removed = scaler.consolidate(cluster, [], now_tick=10)
    assert removed == []
    assert len(cluster.nodes) == 2


def test_engine_provisions_and_runs_burst_job_then_consolidates():
    nodes = [
        Node("node-a", cpu_total=8, mem_total_gb=32, gpu_total=2),
        Node("node-b", cpu_total=8, mem_total_gb=32, gpu_total=2),
    ]
    engine = Engine(
        nodes,
        autoscaler=Autoscaler(idle_ttl_ticks=5),
        slo=SLOTracker(),
        throttle_burst=10,
    )
    sdk = BatchSDK(engine)
    # A 4-GPU job fits on no existing node: the autoscaler must provision.
    tid = sdk.submit_job("gpu-burst", "ml-training", cpu=8, mem_gb=32, gpu=4,
                         duration_ticks=2)
    task = sdk.wait(tid, max_ticks=20)
    assert task.state is TaskState.SUCCEEDED
    assert engine.autoscaler.nodes_provisioned == 1
    assert engine.slo.placement_success_rate == 1.0
    # Drain, then let the empty provisioned node sit idle past its TTL.
    for _ in range(8):
        engine.tick()
    assert engine.autoscaler.nodes_removed == 1
    assert len(engine.cluster.nodes) == 2
