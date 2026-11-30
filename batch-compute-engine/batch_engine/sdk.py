"""Python SDK over the batch compute engine.

Mirrors the BatchAPI split: a low-level core engine plus a Python SDK that
engineers use to submit, wait on, cancel and list jobs without touching the
core directly.
"""
from __future__ import annotations

from .engine import Engine
from .tasks import Task, TaskState


class BatchSDK:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def submit_job(
        self,
        name: str,
        tenant: str,
        cpu: float = 1.0,
        mem_gb: float = 1.0,
        gpu: int = 0,
        priority: int = 5,
        duration_ticks: int = 1,
        max_retries: int = 2,
    ) -> str:
        task = Task(
            tenant=tenant,
            name=name,
            cpu=cpu,
            mem_gb=mem_gb,
            gpu=gpu,
            priority=priority,
            duration_ticks=duration_ticks,
            max_retries=max_retries,
        )
        return self.engine.submit(task)

    def get_job(self, task_id: str) -> Task:
        return self.engine.get(task_id)

    def cancel_job(self, task_id: str) -> bool:
        return self.engine.cancel(task_id)

    def list_jobs(self, tenant: str | None = None, state: TaskState | None = None) -> list[Task]:
        return self.engine.tasks_for(tenant=tenant, state=state)

    def wait(self, task_id: str, max_ticks: int = 100) -> Task:
        """Advance the engine until the job reaches a terminal state."""
        for _ in range(max_ticks):
            task = self.engine.get(task_id)
            if task.is_terminal:
                return task
            self.engine.tick()
        return self.engine.get(task_id)
