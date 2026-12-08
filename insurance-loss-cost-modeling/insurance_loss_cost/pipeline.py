"""Airflow-style pipeline DAG, run locally.

Tasks run in dependency order with one retry each, and every run writes
a manifest (task, status, duration, error). This mirrors an Airflow
DAG's shape — ordered tasks, retries, a run record — without needing an
Airflow scheduler. In production the same five tasks become DAG tasks
with the same names.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class Task:
    name: str
    fn: object
    depends_on: list[str] = field(default_factory=list)
    retries: int = 1


class Pipeline:
    """Minimal DAG runner: topological order, retries, manifest."""

    def __init__(self, tasks: list[Task]):
        self.tasks = {t.name: t for t in tasks}
        if len(self.tasks) != len(tasks):
            raise ValueError("duplicate task name")

    def _order(self) -> list[str]:
        visited: list[str] = []
        seen: set[str] = set()

        def visit(name: str, stack: set[str]) -> None:
            if name in seen:
                return
            if name in stack:
                raise ValueError(f"cycle in DAG at task {name}")
            if name not in self.tasks:
                raise ValueError(f"unknown dependency {name}")
            stack.add(name)
            for dep in self.tasks[name].depends_on:
                visit(dep, stack)
            stack.discard(name)
            seen.add(name)
            visited.append(name)

        for task_name in self.tasks:
            visit(task_name, set())
        return visited

    def run(self, context: dict) -> dict:
        """Run every task; returns the manifest dict."""
        manifest: dict = {"tasks": {}, "status": "success"}
        for name in self._order():
            task = self.tasks[name]
            started = time.time()
            last_error: Exception | None = None
            attempts = 0
            for attempt in range(task.retries + 1):
                attempts = attempt + 1
                try:
                    task.fn(context)
                    last_error = None
                    break
                except Exception as exc:  # noqa: BLE001 - retried, then recorded
                    last_error = exc
            duration = round(time.time() - started, 3)
            if last_error is None:
                manifest["tasks"][name] = {"status": "success", "attempts": attempts, "duration_s": duration}
            else:
                manifest["tasks"][name] = {
                    "status": "failed",
                    "attempts": attempts,
                    "duration_s": duration,
                    "error": str(last_error),
                }
                manifest["status"] = "failed"
                break
        return manifest
