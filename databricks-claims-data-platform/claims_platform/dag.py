"""Airflow / Dagster-style orchestration for the claims lakehouse.

The ADF-style runner in ``orchestration.py`` executes a declarative
pipeline; this module is the Airflow/Dagster-shaped scheduler the role
asks for: explicit task objects with dependencies, per-task retry with
exponential backoff, persistent run state so a re-run for the same
logical date is idempotent, backfill over a date range that only runs
missing or failed dates, data-quality checks (schema/drift, row counts,
freshness) run as tasks, and SLA monitoring that flags tasks over their
duration budget.

Nothing here talks to Airflow or Dagster — the DAG runs locally with the
same tasks the real pipeline already has, so every run is reproducible
and every claim in the state file is checkable. The mapping to a real
orchestrator is one-to-one: a ``Task`` is an Airflow ``PythonOperator``
or a Dagster ``@asset``/``@op``, ``run_dag`` is a DAG run for one
logical date, ``backfill`` is ``airflow dags backfill`` / a Dagster
partition backfill, and the JSON state file is the orchestrator's run
metadata store.

Run state lives in ``runs/state.json`` (or a path passed in) and records,
per logical date, each task's status, attempts, duration, and error.
A task that already succeeded for a logical date is skipped on re-run —
the load is idempotent: re-running a date never double-loads a partition.
"""
import json
import os
import time
from dataclasses import dataclass, field
from datetime import date, timedelta

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_STATE = os.path.join(BASE, "runs", "state.json")


@dataclass
class Task:
    """One orchestrated step: a callable plus its scheduling contract."""
    name: str
    fn: object  # fn(logical_date: str) -> dict (quality/summary of the step)
    depends_on: list = field(default_factory=list)
    retries: int = 2
    retry_delay_s: int = 60
    sla_seconds: int = 600


@dataclass
class Dag:
    name: str
    tasks: list
    schedule: str = "@daily"

    def task_map(self):
        return {t.name: t for t in self.tasks}

    def topo_order(self):
        """Task names in dependency order (Kahn's algorithm); cycle raises."""
        deps = {t.name: set(t.depends_on) for t in self.tasks}
        order, ready = [], [n for n, d in deps.items() if not d]
        while ready:
            name = ready.pop(0)
            order.append(name)
            for other, d in deps.items():
                if name in d:
                    d.discard(name)
                    if not d:
                        ready.append(other)
        if len(order) != len(self.tasks):
            raise ValueError("dag has a dependency cycle")
        return order


# ---------------------------------------------------------------- run state

def load_state(path=DEFAULT_STATE):
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        return json.load(f)


def save_state(state, path=DEFAULT_STATE):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(state, f, indent=2, sort_keys=True)


def _task_succeeded(state, logical_date, task_name):
    run = state.get(logical_date, {})
    task = run.get("tasks", {}).get(task_name, {})
    return task.get("status") == "succeeded"


# ------------------------------------------------------- data-quality checks

def check_schema_drift(frame, expected):
    """Compare a frame's columns/dtypes to the expected schema.

    ``expected`` maps column name -> pandas dtype string (e.g. "int64",
    "float64", "object"). Returns a list of issue strings; empty = clean.
    A renamed column shows up as one missing + one unexpected column,
    which is exactly how a real schema/drift check reports it. String
    dtypes are compared by family ("object" / "str" / "string" are the
    same family across pandas versions), so a pandas upgrade alone never
    trips the gate.
    """
    STRING_DTYPES = {"object", "str", "string"}
    def _family(dtype):
        return "string" if dtype in STRING_DTYPES else dtype
    issues = []
    actual = {c: str(frame[c].dtype) for c in frame.columns}
    for col, dtype in expected.items():
        if col not in actual:
            issues.append(f"missing column: {col}")
        elif _family(actual[col]) != _family(dtype):
            issues.append(f"dtype drift: {col} is {actual[col]}, expected {dtype}")
    for col in actual:
        if col not in expected:
            issues.append(f"unexpected column: {col}")
    return issues


def check_row_count(actual, minimum, label="rows"):
    """Row-count floor check; returns an issue string or None."""
    if actual < minimum:
        return f"{label}: {actual} rows, below minimum {minimum}"
    return None


def check_freshness(frame, date_col, logical_date, max_lag_days=1):
    """Latest event date must be within ``max_lag_days`` of the logical date.

    Returns an issue string or None. A stale partition is a real pipeline
    failure, not a warning to swallow.
    """
    if frame.empty or date_col not in frame.columns:
        return f"freshness: no rows or missing column {date_col}"
    latest = str(frame[date_col].max())[:10]
    lag = (date.fromisoformat(logical_date) - date.fromisoformat(latest)).days
    if lag > max_lag_days:
        return f"freshness: latest {date_col} {latest} is {lag} days before {logical_date}"
    return None


# ---------------------------------------------------------------- SLA monitor

def sla_report(run_record, dag):
    """Tasks whose duration exceeded their SLA budget.

    Returns a list of {task, duration_s, sla_seconds, over_s}; empty =
    the run met every SLA. This is the same check a scheduler's SLA
    callback / Dagster run monitor performs after a run.
    """
    breaches = []
    tasks = dag.task_map()
    for name, rec in run_record.get("tasks", {}).items():
        task = tasks.get(name)
        if task is None or rec.get("status") != "succeeded":
            continue
        duration = rec.get("duration_s", 0)
        if duration > task.sla_seconds:
            breaches.append({"task": name, "duration_s": duration,
                             "sla_seconds": task.sla_seconds,
                             "over_s": round(duration - task.sla_seconds, 3)})
    return breaches


# ------------------------------------------------------------------ DAG runner

def _backoff_delay(task, attempt):
    """Exponential backoff: retry_delay_s * 2**(attempt-1)."""
    return task.retry_delay_s * (2 ** (attempt - 1))


def run_dag(dag, logical_date, state_path=DEFAULT_STATE, sleep=time.sleep):
    """Run one DAG run for ``logical_date``; returns the run record.

    Idempotent: a task that already succeeded for this logical date is
    recorded as ``skipped_idempotent`` and not re-executed, so re-running
    a date never double-loads a partition. A failed task is retried up to
    ``task.retries`` with exponential backoff; if it still fails the run
    stops and the failure is recorded, so a later backfill can retry it.
    ``sleep`` is injectable so tests never wait on a real backoff.
    """
    state = load_state(state_path)
    run = state.setdefault(logical_date, {"dag": dag.name, "status": "running",
                                          "tasks": {}})
    order = dag.topo_order()
    tasks = dag.task_map()
    for name in order:
        task = tasks[name]
        if _task_succeeded(state, logical_date, name):
            run["tasks"][name] = {"status": "skipped_idempotent", "attempts": 0,
                                  "duration_s": 0}
            continue
        attempts = 0
        while True:
            attempts += 1
            started = time.time()
            try:
                result = task.fn(logical_date)
                run["tasks"][name] = {"status": "succeeded", "attempts": attempts,
                                      "duration_s": round(time.time() - started, 3),
                                      "result": result}
                break
            except Exception as exc:  # noqa: BLE001 - retried per policy, then recorded
                if attempts > task.retries:
                    run["tasks"][name] = {"status": "failed", "attempts": attempts,
                                          "duration_s": round(time.time() - started, 3),
                                          "error": str(exc)}
                    run["status"] = "failed"
                    save_state(state, state_path)
                    return run
                sleep(_backoff_delay(task, attempts))
    run["status"] = "succeeded"
    run["sla_breaches"] = sla_report(run, dag)
    save_state(state, state_path)
    return run


def backfill(dag, start_date, end_date, state_path=DEFAULT_STATE, sleep=time.sleep):
    """Run every logical date in [start_date, end_date] that is not already
    fully succeeded; dates that already succeeded are left untouched.
    Returns {date: run_record} for the dates actually run."""
    state = load_state(state_path)
    out = {}
    current = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    while current <= end:
        day = current.isoformat()
        if state.get(day, {}).get("status") != "succeeded":
            out[day] = run_dag(dag, day, state_path=state_path, sleep=sleep)
            state = load_state(state_path)
        current += timedelta(days=1)
    return out
