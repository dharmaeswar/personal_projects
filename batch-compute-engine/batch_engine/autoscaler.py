"""Cluster autoscaling: Karpenter-style node provisioning and consolidation.

The Compute team runs a 24x7 Kubernetes platform; a static fleet either
wastes capacity or strands work. This module watches the engine and keeps
the fleet right-sized:

- Provisioning: an admitted task that fits on no alive node triggers a
  scale-up. The autoscaler picks the cheapest instance type that fits the
  largest pending task, bin-packs other pending tasks onto the new node,
  and repeats until every placeable pending task is covered or the node
  cap is reached. A task larger than every instance type is never
  provisionable and is left alone.
- Consolidation: an alive node the autoscaler itself provisioned, with no
  tasks allocated, that has sat idle for at least `idle_ttl_ticks` is
  drained and removed, at most `max_removals_per_cycle` nodes per tick
  (the disruption budget), and never the last node. Nodes with running
  tasks are never touched, and the static base fleet is out of scope:
  the autoscaler only consolidates capacity it added.

All decisions are deterministic and tick-based, like the rest of the
engine; no cloud API is called.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass

from .scheduler import Node
from .tasks import Task, TaskState


@dataclass(frozen=True)
class InstanceType:
    """A provisionable node shape, with a relative cost weight."""

    name: str
    cpu: float
    mem_gb: float
    gpu: int = 0
    cost: float = 1.0


DEFAULT_INSTANCE_TYPES = (
    InstanceType("small", cpu=2, mem_gb=8, gpu=0, cost=1.0),
    InstanceType("medium", cpu=4, mem_gb=16, gpu=0, cost=2.0),
    InstanceType("large", cpu=8, mem_gb=32, gpu=2, cost=4.0),
    InstanceType("xlarge", cpu=16, mem_gb=64, gpu=4, cost=8.0),
)


class Autoscaler:
    """Provision nodes for unschedulable work; consolidate idle nodes."""

    def __init__(
        self,
        instance_types=None,
        max_nodes: int = 10,
        idle_ttl_ticks: int = 5,
        max_removals_per_cycle: int = 1,
    ) -> None:
        self.instance_types = tuple(instance_types or DEFAULT_INSTANCE_TYPES)
        self.max_nodes = max_nodes
        self.idle_ttl_ticks = idle_ttl_ticks
        self.max_removals_per_cycle = max_removals_per_cycle
        self.nodes_provisioned = 0
        self.nodes_removed = 0
        self._ids = itertools.count(1)
        self._idle_since: dict[str, int] = {}
        self._provisioned: set[str] = set()  # nodes this autoscaler added

    # -- provisioning ----------------------------------------------------
    def _cheapest_fitting_type(self, task: Task) -> InstanceType | None:
        fitting = [
            t
            for t in self.instance_types
            if task.cpu <= t.cpu and task.mem_gb <= t.mem_gb and task.gpu <= t.gpu
        ]
        if not fitting:
            return None
        return min(fitting, key=lambda t: (t.cost, t.cpu, t.mem_gb, t.name))

    def provision_for_pending(
        self, pending: list[Task], cluster, now_tick: int
    ) -> list[Node]:
        """Add nodes so pending tasks that fit nowhere can be placed.

        Only tasks that fit on no alive node (including nodes provisioned
        earlier in this call) trigger provisioning.
        """
        new_nodes: list[Node] = []
        alive = [n for n in cluster.nodes.values() if n.alive]
        unplaced = [t for t in pending if not any(n.fits(t) for n in alive)]
        # Largest first, so one new node covers as much pending work as it can.
        for task in sorted(unplaced, key=lambda t: (-t.cpu, -t.mem_gb, -t.gpu)):
            if any(n.fits(task) for n in new_nodes):
                continue  # an earlier new node already covers this task
            itype = self._cheapest_fitting_type(task)
            if itype is None:
                continue  # larger than every instance type: unprovisionable
            alive_count = sum(1 for n in cluster.nodes.values() if n.alive)
            if alive_count + len(new_nodes) >= self.max_nodes:
                break
            node = Node(
                f"auto-{next(self._ids):03d}",
                cpu_total=itype.cpu,
                mem_total_gb=itype.mem_gb,
                gpu_total=itype.gpu,
            )
            cluster.add_node(node, now_tick)
            new_nodes.append(node)
            self.nodes_provisioned += 1
            self._provisioned.add(node.id)
            self._idle_since[node.id] = now_tick
        return new_nodes

    # -- consolidation ---------------------------------------------------
    def consolidate(self, cluster, tasks: list[Task], now_tick: int) -> list[str]:
        """Remove idle empty nodes past their TTL, within the disruption budget."""
        removed: list[str] = []
        busy = {t.node_id for t in tasks if t.state is TaskState.RUNNING}
        for node in sorted(cluster.nodes.values(), key=lambda n: n.id):
            if len(removed) >= self.max_removals_per_cycle:
                break
            if node.id not in self._provisioned:
                continue  # static base fleet: not the autoscaler's to remove
            if not node.alive or node.id in busy or node.tasks:
                self._idle_since.pop(node.id, None)
                continue
            idle_since = self._idle_since.setdefault(node.id, now_tick)
            if now_tick - idle_since < self.idle_ttl_ticks:
                continue
            alive_count = sum(
                1 for n in cluster.nodes.values() if n.alive
            ) - len(removed)
            if alive_count <= 1:
                break  # never remove the last node
            cluster.remove_node(node.id)
            self._idle_since.pop(node.id, None)
            self._provisioned.discard(node.id)
            self.nodes_removed += 1
            removed.append(node.id)
        return removed
