"""Cluster membership and node-failure handling.

Nodes send heartbeats; a node whose heartbeat is stale past the timeout is
declared failed. A failure only affects the tasks that were running on that
node — they are returned for rescheduling instead of cascading across the
cluster.
"""
from __future__ import annotations

from .scheduler import Node
from .tasks import Task, TaskState


class Cluster:
    def __init__(self, nodes: list[Node]) -> None:
        self.nodes: dict[str, Node] = {n.id: n for n in nodes}
        self.last_heartbeat: dict[str, int] = {n.id: 0 for n in nodes}

    def heartbeat(self, node_id: str, now_tick: int) -> None:
        if node_id not in self.nodes:
            raise KeyError(f"unknown node {node_id}")
        self.last_heartbeat[node_id] = now_tick

    def stale_nodes(self, now_tick: int, timeout_ticks: int) -> list[Node]:
        return [
            n
            for n in self.nodes.values()
            if n.alive and now_tick - self.last_heartbeat[n.id] > timeout_ticks
        ]

    def fail_node(self, node_id: str, tasks: list[Task]) -> list[Task]:
        """Mark a node dead and hand back its running tasks for rescheduling.

        Only the tasks on this node are touched: failure isolation means a
        single node failure never cascades to the rest of the cluster.
        """
        node = self.nodes[node_id]
        node.alive = False
        affected = [t for t in tasks if t.state is TaskState.RUNNING and t.node_id == node_id]
        for task in affected:
            node.release(task)
            task.transition(TaskState.QUEUED)
        return affected

    def recover_node(self, node_id: str, now_tick: int) -> None:
        node = self.nodes[node_id]
        node.alive = True
        self.last_heartbeat[node_id] = now_tick
