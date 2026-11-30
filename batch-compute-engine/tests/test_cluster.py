"""Cluster heartbeats and failure isolation."""
from batch_engine.cluster import Cluster
from batch_engine.scheduler import Node
from batch_engine.tasks import Task, TaskState


def _cluster_with_running_task():
    node = Node("n1", cpu_total=4, mem_total_gb=8)
    other = Node("n2", cpu_total=4, mem_total_gb=8)
    cluster = Cluster([node, other])
    task = Task(tenant="a", name="t", cpu=2, mem_gb=4)
    task.transition(TaskState.ADMITTED)
    task.transition(TaskState.RUNNING)
    task.node_id = "n1"
    node.allocate(task)
    return cluster, node, other, task


def test_stale_heartbeat_detection():
    cluster, node, other, _ = _cluster_with_running_task()
    cluster.heartbeat("n1", 0)
    cluster.heartbeat("n2", 0)
    cluster.heartbeat("n1", 5)
    stale = cluster.stale_nodes(now_tick=6, timeout_ticks=3)
    assert [n.id for n in stale] == ["n2"]


def test_node_failure_only_affects_its_tasks():
    cluster, node, other, task = _cluster_with_running_task()
    untouched = Task(tenant="b", name="u", cpu=1, mem_gb=1)
    untouched.transition(TaskState.ADMITTED)
    untouched.transition(TaskState.RUNNING)
    untouched.node_id = "n2"
    other.allocate(untouched)
    affected = cluster.fail_node("n1", [task, untouched])
    assert affected == [task]
    assert task.state is TaskState.QUEUED
    assert task.node_id is None
    assert untouched.state is TaskState.RUNNING
    assert node.alive is False
    assert other.alive is True


def test_recover_node_comes_back_alive():
    cluster, node, _, _ = _cluster_with_running_task()
    cluster.fail_node("n1", [])
    cluster.recover_node("n1", now_tick=10)
    assert node.alive is True
    stale_ids = [n.id for n in cluster.stale_nodes(now_tick=11, timeout_ticks=3)]
    assert "n1" not in stale_ids  # recovered node heartbeated at tick 10
