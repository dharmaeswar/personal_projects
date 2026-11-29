"""Node and cluster state models for GPU cluster readiness checks.

All data is synthetic and local. A node here is a plain data object, not a
real machine, GPU, or scheduler entry: the project models the *logic* of
pre-validation readiness checks (node, scheduler, GPU, services) on
in-memory snapshots, so the checks, metrics, alerts, and runbooks can be
tested without a real HPC cluster.
"""

from __future__ import annotations

from dataclasses import dataclass, field


# Node states mirror the workload-manager vocabulary used in the NVIDIA
# NVIS posting (SLURM-style): idle, allocated, down, drained, unknown.
NODE_STATES = ("idle", "allocated", "down", "drained", "unknown")


@dataclass
class GpuState:
    """One GPU on a node, as a synthetic telemetry snapshot."""

    index: int
    healthy: bool = True
    temperature_c: float = 42.0
    power_w: float = 110.0
    memory_used_gib: float = 12.0
    memory_total_gib: float = 80.0
    utilization_pct: float = 0.0
    error_count: int = 0  # e.g. Xid-style error counter, synthetic

    @property
    def memory_used_pct(self) -> float:
        if self.memory_total_gib <= 0:
            return 0.0
        return 100.0 * self.memory_used_gib / self.memory_total_gib

    def is_failed(self) -> bool:
        """A GPU counts as failed when it is unhealthy or logging errors."""
        return (not self.healthy) or self.error_count > 0


@dataclass
class NodeState:
    """One compute node in a synthetic cluster snapshot."""

    name: str
    state: str = "idle"  # idle | allocated | down | drained | unknown
    gpus: list[GpuState] = field(default_factory=list)
    cpu_used_pct: float = 10.0
    memory_used_pct: float = 20.0
    disk_free_pct: float = 60.0
    load_1m: float = 1.0
    services_up: dict[str, bool] = field(default_factory=dict)
    last_heartbeat_seconds_ago: float = 5.0
    running_jobs: int = 0

    def __post_init__(self) -> None:
        if self.state not in NODE_STATES:
            raise ValueError(f"unknown node state: {self.state!r}")

    @property
    def gpu_count(self) -> int:
        return len(self.gpus)

    @property
    def failed_gpus(self) -> list[GpuState]:
        return [g for g in self.gpus if g.is_failed()]

    @property
    def heartbeat_stale(self) -> bool:
        """A node that has not reported in 60 s is treated as unreachable."""
        return self.last_heartbeat_seconds_ago > 60.0


@dataclass
class SchedulerState:
    """Synthetic workload-manager (SLURM-style) health snapshot."""

    responsive: bool = True
    queue_depth: int = 0
    pending_jobs: int = 0
    running_jobs: int = 0
    down_nodes_reported: int = 0
    drained_nodes_reported: int = 0
    last_response_ms: float = 12.0


@dataclass
class ClusterSnapshot:
    """A whole-cluster snapshot: nodes plus scheduler state."""

    name: str
    nodes: list[NodeState] = field(default_factory=list)
    scheduler: SchedulerState = field(default_factory=SchedulerState)

    @property
    def node_count(self) -> int:
        return len(self.nodes)

    @property
    def nodes_by_state(self) -> dict[str, int]:
        counts: dict[str, int] = {s: 0 for s in NODE_STATES}
        for node in self.nodes:
            counts[node.state] += 1
        return counts

    @property
    def total_gpus(self) -> int:
        return sum(n.gpu_count for n in self.nodes)

    @property
    def failed_gpus(self) -> int:
        return sum(len(n.failed_gpus) for n in self.nodes)

    @property
    def available_gpus(self) -> int:
        """GPUs on idle or allocated nodes that are not failed."""
        return sum(
            n.gpu_count - len(n.failed_gpus)
            for n in self.nodes
            if n.state in ("idle", "allocated")
        )
