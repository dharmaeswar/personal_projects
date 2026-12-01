"""GPU-aware scheduler: place an inference request on a node.

Placement order, matching what an inference platform actually wants:
1. A warm node — the model is already loaded there, so the request
   starts at once and no extra GPU memory is reserved.
2. Otherwise the least-utilized node that fits the model, preferring
   the caller's preferred provider when one is given.
A request that fits nowhere is left queued, never forced onto a node
that cannot hold it.
"""

from dataclasses import dataclass


@dataclass
class Placement:
    node_name: str
    cluster_name: str
    provider: str
    warm: bool
    cold_start_seconds: float


class Scheduler:
    def __init__(self, inventory, cold_start_estimator=None):
        """cold_start_estimator: fn(node_name, model) -> seconds, optional."""
        self.inventory = inventory
        self.cold_start_estimator = cold_start_estimator or (lambda n, m: 0.0)

    def schedule(self, request, preferred_provider=None):
        """Return a Placement, or None when nothing fits right now."""
        # 1. Warm node: model already loaded, memory already reserved.
        for node in self.inventory.warm_nodes(request.model):
            cluster = self._cluster_of(node)
            if preferred_provider and cluster.provider != preferred_provider:
                continue
            return Placement(
                node_name=node.name,
                cluster_name=cluster.name,
                provider=cluster.provider,
                warm=True,
                cold_start_seconds=0.0,
            )
        # 2. Least-utilized node that fits, provider preference first.
        candidates = []
        for cluster in self.inventory.clusters.values():
            if preferred_provider and cluster.provider != preferred_provider:
                continue
            for node in cluster.nodes_that_fit(request.memory_gib):
                candidates.append((node, cluster))
        if not candidates and preferred_provider:
            # Fall back to any provider rather than leaving it queued.
            for cluster in self.inventory.clusters.values():
                for node in cluster.nodes_that_fit(request.memory_gib):
                    candidates.append((node, cluster))
        if not candidates:
            return None
        candidates.sort(key=lambda nc: (nc[0].utilization, nc[0].name))
        node, cluster = candidates[0]
        return Placement(
            node_name=node.name,
            cluster_name=cluster.name,
            provider=cluster.provider,
            warm=False,
            cold_start_seconds=self.cold_start_estimator(node.name, request.model),
        )

    def place(self, request, placement):
        """Reserve the memory for a cold placement. Warm needs no reserve."""
        if placement.warm:
            return
        for cluster in self.inventory.clusters.values():
            for node in cluster.nodes:
                if node.name == placement.node_name:
                    node.place(request.model, request.memory_gib)
                    return

    def _cluster_of(self, node):
        for cluster in self.inventory.clusters.values():
            if node in cluster.nodes:
                return cluster
        raise ValueError("node %s is in no cluster" % node.name)
