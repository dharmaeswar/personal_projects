"""GPU node and cluster inventory for a multi-cloud inference platform.

A cluster is one Kubernetes cluster on one cloud (or bare metal) with a
pool of GPU nodes. The scheduler asks the inventory which nodes can fit a
model; nothing here talks to a real cloud or cluster — it is a plain
in-memory model of capacity, written to make scheduling decisions testable.
"""

from dataclasses import dataclass, field


@dataclass
class GpuNode:
    """One GPU node in a cluster."""

    name: str
    gpu_type: str
    gpu_count: int
    gpu_memory_gib: float  # memory per GPU, GiB
    used_memory_gib: float = 0.0
    loaded_models: set = field(default_factory=set)

    @property
    def free_memory_gib(self):
        return self.gpu_count * self.gpu_memory_gib - self.used_memory_gib

    @property
    def utilization(self):
        total = self.gpu_count * self.gpu_memory_gib
        if total <= 0:
            return 1.0
        return self.used_memory_gib / total

    def can_fit(self, memory_gib):
        """True when the node has enough free GPU memory for the model."""
        return self.free_memory_gib >= memory_gib

    def place(self, model, memory_gib):
        """Reserve memory and mark the model loaded. Raises on overcommit."""
        if not self.can_fit(memory_gib):
            raise ValueError(
                "node %s cannot fit %.1f GiB (%.1f GiB free)"
                % (self.name, memory_gib, self.free_memory_gib)
            )
        self.used_memory_gib += memory_gib
        self.loaded_models.add(model)

    def release(self, model, memory_gib):
        """Free the memory reserved for a model."""
        self.used_memory_gib = max(0.0, self.used_memory_gib - memory_gib)
        self.loaded_models.discard(model)


@dataclass
class Cluster:
    """One Kubernetes cluster on one cloud provider."""

    name: str
    provider: str  # e.g. "aws", "gcp", "bare-metal"
    region: str
    nodes: list = field(default_factory=list)

    def add_node(self, node):
        self.nodes.append(node)

    @property
    def total_gpu_memory_gib(self):
        return sum(n.gpu_count * n.gpu_memory_gib for n in self.nodes)

    @property
    def free_gpu_memory_gib(self):
        return sum(n.free_memory_gib for n in self.nodes)

    @property
    def utilization(self):
        total = self.total_gpu_memory_gib
        if total <= 0:
            return 1.0
        return 1.0 - self.free_gpu_memory_gib / total

    def nodes_that_fit(self, memory_gib):
        return [n for n in self.nodes if n.can_fit(memory_gib)]


class Inventory:
    """All clusters the platform can schedule onto."""

    def __init__(self):
        self.clusters = {}

    def add_cluster(self, cluster):
        if cluster.name in self.clusters:
            raise ValueError("cluster %s already registered" % cluster.name)
        self.clusters[cluster.name] = cluster

    def get(self, name):
        return self.clusters[name]

    def all_nodes(self):
        return [n for c in self.clusters.values() for n in c.nodes]

    def providers(self):
        return sorted({c.provider for c in self.clusters.values()})

    def warm_nodes(self, model):
        """Nodes that already have the model loaded — the warm path."""
        return [n for n in self.all_nodes() if model in n.loaded_models]
