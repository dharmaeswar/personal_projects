"""The batch compute engine: admission, scheduling, execution, recovery.

One tick of the engine, in order:
1. Advance running tasks; finished tasks release their node resources.
2. Detect stale-heartbeat nodes and reschedule only their tasks.
3. Admit queued tasks whose tenant throttle allows and whose task lock is free.
4. Schedule admitted tasks in fair-share order, preempting when needed.

Task execution is simulated (one tick of work per tick); the engine models the
control-plane logic — lifecycle, scheduling, locking, throttling, failure
handling — not real process execution.
"""
from __future__ import annotations

from .autoscaler import Autoscaler
from .cluster import Cluster
from .locks import LockManager, TenantThrottles
from .scheduler import Node, Scheduler
from .slo import SLOTracker
from .tasks import Task, TaskState


class Engine:
    def __init__(
        self,
        nodes: list[Node],
        heartbeat_timeout_ticks: int = 3,
        throttle_rate: float = 1.0,
        throttle_burst: int = 5,
        autoscaler: Autoscaler | None = None,
        slo: SLOTracker | None = None,
    ) -> None:
        self.cluster = Cluster(nodes)
        self.scheduler = Scheduler()
        self.locks = LockManager()
        self.throttles = TenantThrottles(throttle_rate, throttle_burst)
        self.heartbeat_timeout = heartbeat_timeout_ticks
        # Optional platform layers; None keeps the original engine behaviour.
        self.autoscaler = autoscaler
        self.slo = slo
        self.tasks: dict[str, Task] = {}
        self.now = 0
        self.preemptions = 0
        self.node_failures = 0
        # Nodes that stopped reporting (e.g. network partition) while still
        # marked alive; the engine detects them via stale heartbeats.
        self._silent_nodes: set[str] = set()
        # Fencing tokens held while a task is ADMITTED; released once it is
        # scheduled, so a preempted or failed task can be admitted again.
        self._admission_tokens: dict[str, str] = {}

    # -- submission ------------------------------------------------------
    def submit(self, task: Task) -> str:
        self.tasks[task.id] = task
        if self.slo is not None:
            self.slo.record_submitted(task.id, self.now)
        return task.id

    def get(self, task_id: str) -> Task:
        return self.tasks[task_id]

    def cancel(self, task_id: str) -> bool:
        task = self.tasks[task_id]
        if task.is_terminal:
            return False
        if task.state is TaskState.RUNNING and task.node_id:
            self.cluster.nodes[task.node_id].release(task)
        self._release_admission_lock(task_id)
        task.transition(TaskState.CANCELLED)
        return True

    # -- failure injection ------------------------------------------------
    def fail_node(self, node_id: str) -> list[Task]:
        affected = self.cluster.fail_node(node_id, list(self.tasks.values()))
        self.node_failures += 1
        return affected

    def stop_heartbeats(self, node_id: str) -> None:
        """Simulate a node going silent (e.g. network partition). It stays
        marked alive until the engine declares it stale and fails it."""
        self._silent_nodes.add(node_id)

    def resume_heartbeats(self, node_id: str) -> None:
        self._silent_nodes.discard(node_id)

    # -- one tick ---------------------------------------------------------
    def tick(self) -> None:
        self.now += 1
        for node_id, node in self.cluster.nodes.items():
            if node.alive and node_id not in self._silent_nodes:
                self.cluster.heartbeat(node_id, self.now)
        self._advance_running()
        self._recover_stale_nodes()
        self._admit_queued()
        if self.autoscaler is not None:
            admitted = [t for t in self.tasks.values() if t.state is TaskState.ADMITTED]
            self.autoscaler.provision_for_pending(admitted, self.cluster, self.now)
        self._schedule_admitted()
        if self.autoscaler is not None:
            self.autoscaler.consolidate(
                self.cluster, list(self.tasks.values()), self.now
            )

    def _advance_running(self) -> None:
        for task in list(self.tasks.values()):
            if task.state is not TaskState.RUNNING:
                continue
            task.remaining_ticks -= 1
            if task.remaining_ticks > 0:
                continue
            node = self.cluster.nodes[task.node_id] if task.node_id else None
            if node is not None:
                node.release(task)
            task.transition(TaskState.SUCCEEDED)

    def _recover_stale_nodes(self) -> None:
        for node in self.cluster.stale_nodes(self.now, self.heartbeat_timeout):
            self.fail_node(node.id)

    def _admit_queued(self) -> None:
        for task in sorted(
            (t for t in self.tasks.values() if t.state is TaskState.QUEUED),
            key=lambda t: t.seq,
        ):
            if not self.throttles.allow(task.tenant, self.now):
                continue  # throttled: stays queued, retried next tick
            token = self.locks.acquire(f"task:{task.id}", "engine", ttl_ticks=10, now_tick=self.now)
            if token is None:
                continue
            self._admission_tokens[task.id] = token
            task.transition(TaskState.ADMITTED)

    def _release_admission_lock(self, task_id: str) -> None:
        token = self._admission_tokens.pop(task_id, None)
        if token is not None:
            self.locks.release(f"task:{task_id}", token)

    def _schedule_admitted(self) -> None:
        tasks = list(self.tasks.values())
        nodes = list(self.cluster.nodes.values())
        while True:
            admitted = [t for t in tasks if t.state is TaskState.ADMITTED]
            if not admitted:
                return
            ordered = self.scheduler.order(admitted, tasks, nodes)
            placed_any = False
            for task in ordered:
                node = self.scheduler.best_fit_node(task, nodes)
                if node is None:
                    victim = self.scheduler.preemption_candidate(task, tasks, nodes)
                    if victim is None:
                        continue
                    victim_node = self.cluster.nodes[victim.node_id]
                    victim_node.release(victim)
                    victim.transition(TaskState.QUEUED)
                    self.preemptions += 1
                    node = self.scheduler.best_fit_node(task, nodes)
                    if node is None:
                        continue
                node.allocate(task)
                task.node_id = node.id
                task.transition(TaskState.RUNNING)
                self._release_admission_lock(task.id)
                if self.slo is not None:
                    self.slo.record_started(task.id, self.now)
                    self.slo.record_placement_attempt(True)
                placed_any = True
            if not placed_any:
                if self.slo is not None:
                    for task in admitted:
                        if task.state is TaskState.ADMITTED:
                            self.slo.record_placement_attempt(False)
                return

    # -- inspection --------------------------------------------------------
    def counts_by_state(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for task in self.tasks.values():
            counts[task.state.value] = counts.get(task.state.value, 0) + 1
        return counts

    def tasks_for(self, tenant: str | None = None, state: TaskState | None = None) -> list[Task]:
        return [
            t
            for t in self.tasks.values()
            if (tenant is None or t.tenant == tenant)
            and (state is None or t.state is state)
        ]
