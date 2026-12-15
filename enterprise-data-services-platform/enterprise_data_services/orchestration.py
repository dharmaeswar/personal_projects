"""Airflow-style orchestration.

A DAG is a list of tasks with dependencies. Tasks run in dependency order;
a failing task is retried once, and if it still fails its downstream tasks
are skipped — never run on a broken upstream. The run report records every
task's status, attempts, and error, so a failed run is diagnosable.
"""

from dataclasses import dataclass, field


@dataclass
class Task:
    name: str
    fn: object  # callable(context) -> any
    retries: int = 1
    depends_on: list = field(default_factory=list)


class DAG:
    def __init__(self, tasks):
        self.tasks = list(tasks)
        names = {t.name for t in self.tasks}
        for task in self.tasks:
            for dep in task.depends_on:
                if dep not in names:
                    raise ValueError(f"task {task.name} depends on unknown task {dep}")

    def run(self, context=None):
        context = dict(context or {})
        report = {"tasks": {}, "success": True}
        for task in self.tasks:
            blocked = any(
                report["tasks"].get(dep, {}).get("status") != "success"
                for dep in task.depends_on
            )
            if blocked:
                report["tasks"][task.name] = {
                    "status": "skipped",
                    "attempts": 0,
                    "error": "upstream task failed or skipped",
                }
                report["success"] = False
                continue
            attempts = 0
            error = None
            while attempts <= task.retries:
                attempts += 1
                try:
                    context[task.name] = task.fn(context)
                    error = None
                    break
                except Exception as exc:  # noqa: BLE001 - retried, then recorded
                    error = str(exc)
            status = "success" if error is None else "failed"
            report["tasks"][task.name] = {
                "status": status,
                "attempts": attempts,
                "error": error,
            }
            if status == "failed":
                report["success"] = False
        return report
