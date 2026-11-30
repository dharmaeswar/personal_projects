"""Fair-share scheduler for the batch compute engine.

Picks the next task from the tenant with the lowest dominant resource share
(DRF-style fair share across CPU, memory and GPU), then bin-packs it onto the
node with the tightest fit. When nothing fits, a lower-priority task belonging
to a tenant above its fair share may be preempted so an under-share tenant
can run — the multi-tenant stability mechanism.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .tasks import Task, TaskState


@dataclass
class Node:
    id: str
    cpu_total: float
    mem_total_gb: float
    gpu_total: int = 0
    alive: bool = True
    cpu_used: float = 0.0
    mem_used_gb: float = 0.0
    gpu_used: int = 0
    tasks: list = field(default_factory=list)

    def fits(self, task: Task) -> bool:
        return (
            self.alive
            and self.cpu_used + task.cpu <= self.cpu_total
            and self.mem_used_gb + task.mem_gb <= self.mem_total_gb
            and self.gpu_used + task.gpu <= self.gpu_total
        )

    def allocate(self, task: Task) -> None:
        if not self.fits(task):
            raise ValueError(f"task {task.id} does not fit on node {self.id}")
        self.cpu_used += task.cpu
        self.mem_used_gb += task.mem_gb
        self.gpu_used += task.gpu
        self.tasks.append(task.id)

    def release(self, task: Task) -> None:
        self.cpu_used -= task.cpu
        self.mem_used_gb -= task.mem_gb
        self.gpu_used -= task.gpu
        if task.id in self.tasks:
            self.tasks.remove(task.id)

    @property
    def cpu_util(self) -> float:
        return self.cpu_used / self.cpu_total if self.cpu_total else 0.0


class Scheduler:
    """Stateless scheduling decisions over a task set and a node set."""

    def dominant_share(self, tenant: str, tasks: list[Task], nodes: list[Node]) -> float:
        """Largest fraction of any cluster resource the tenant currently holds."""
        cpu_total = sum(n.cpu_total for n in nodes if n.alive)
        mem_total = sum(n.mem_total_gb for n in nodes if n.alive)
        gpu_total = sum(n.gpu_total for n in nodes if n.alive)
        held = [t for t in tasks if t.tenant == tenant and t.state is TaskState.RUNNING]
        if not held:
            return 0.0
        shares = []
        if cpu_total:
            shares.append(sum(t.cpu for t in held) / cpu_total)
        if mem_total:
            shares.append(sum(t.mem_gb for t in held) / mem_total)
        if gpu_total:
            shares.append(sum(t.gpu for t in held) / gpu_total)
        return max(shares) if shares else 0.0

    def order(self, candidates: list[Task], tasks: list[Task], nodes: list[Node]) -> list[Task]:
        """Fair-share order: lowest dominant share first, then priority, then FIFO."""
        return sorted(
            candidates,
            key=lambda t: (self.dominant_share(t.tenant, tasks, nodes), -t.priority, t.seq),
        )

    def best_fit_node(self, task: Task, nodes: list[Node]) -> Node | None:
        """Tightest-fit alive node the task fits on; None when nothing fits."""
        fitting = [n for n in nodes if n.fits(task)]
        if not fitting:
            return None
        return min(
            fitting,
            key=lambda n: (
                (n.cpu_total - n.cpu_used - task.cpu)
                + (n.mem_total_gb - n.mem_used_gb - task.mem_gb),
                n.id,
            ),
        )

    def preemption_candidate(
        self, task: Task, tasks: list[Task], nodes: list[Node]
    ) -> Task | None:
        """A running task that may be preempted so `task` can run.

        Must be lower priority than the incoming task and belong to a tenant
        holding a larger dominant share — preemption never punishes the tenant
        that is already under its fair share.
        """
        my_share = self.dominant_share(task.tenant, tasks, nodes)
        running = [t for t in tasks if t.state is TaskState.RUNNING]
        victims = [
            t
            for t in running
            if t.priority < task.priority
            and self.dominant_share(t.tenant, tasks, nodes) > my_share
        ]
        if not victims:
            return None
        return min(victims, key=lambda t: (t.priority, t.seq))
