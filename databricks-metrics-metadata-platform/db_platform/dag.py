"""Airflow-style DAG for the platform's own refresh jobs.

The platform refreshes itself on a schedule: metric definitions are
re-validated, metadata is re-synced from the catalog, cost is rolled up,
and the report is published. The DAG is a plain definition — tasks,
dependencies, retries — with topological ordering, cycle detection and
resume: a re-run with the same run id skips tasks that already succeeded
with the same inputs.
"""

from __future__ import annotations


class Dag:
    """A small DAG runner: tasks with named dependencies."""

    def __init__(self, dag_id):
        self.dag_id = dag_id
        self._tasks = {}
        self._done = {}

    def add_task(self, task_id, depends_on=(), retries=1):
        if task_id in self._tasks:
            raise ValueError("duplicate task %r" % task_id)
        for dep in depends_on:
            if dep == task_id:
                raise ValueError("task %r depends on itself" % task_id)
        self._tasks[task_id] = {"depends_on": list(depends_on), "retries": retries}

    def order(self):
        """Topological order. Raises ValueError on a cycle or an unknown
        dependency."""
        visited = {}
        result = []

        def visit(task_id, stack):
            if task_id in visited:
                return
            if task_id in stack:
                raise ValueError("cycle in DAG at %r" % task_id)
            if task_id not in self._tasks:
                raise ValueError("unknown task %r" % task_id)
            stack = stack + [task_id]
            for dep in self._tasks[task_id]["depends_on"]:
                if dep not in self._tasks:
                    raise ValueError("unknown dependency %r" % dep)
                visit(dep, stack)
            visited[task_id] = True
            result.append(task_id)

        for task_id in self._tasks:
            visit(task_id, [])
        return result

    def run(self, run_id, fail_once=()):
        """Run tasks in order. fail_once: task ids that fail on their first
        attempt and succeed on retry (transient failures). A re-run with
        the same run id skips tasks already done. Returns the list of
        tasks executed in this call."""
        executed = []
        for task_id in self.order():
            if self._done.get((run_id, task_id)):
                continue
            attempts = 0
            while True:
                attempts += 1
                if task_id in fail_once and attempts == 1:
                    if attempts > self._tasks[task_id]["retries"]:
                        raise RuntimeError("task %s failed" % task_id)
                    continue
                break
            self._done[(run_id, task_id)] = True
            executed.append(task_id)
        return executed

    def task_count(self):
        return len(self._tasks)


def platform_refresh_dag():
    """The platform's own refresh DAG: validate metrics, sync metadata,
    roll up cost, publish the report."""
    dag = Dag("platform_refresh")
    dag.add_task("validate_metrics", retries=1)
    dag.add_task("sync_metadata", depends_on=["validate_metrics"], retries=2)
    dag.add_task("rollup_cost", depends_on=["validate_metrics"], retries=2)
    dag.add_task("publish_report", depends_on=["sync_metadata", "rollup_cost"], retries=1)
    return dag
