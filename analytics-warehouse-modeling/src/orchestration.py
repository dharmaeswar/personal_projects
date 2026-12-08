"""Airflow-style DAG orchestration for the analytics warehouse.

Added Dec 8, 2026 for the Coinbase Data Analytics Engineer role
(P79048): the posting's core work is ETL/ELT pipelines in dbt and
Airflow loading source data into a cloud warehouse (Snowflake) with
tested, reliable, timely delivery, plus resolving pipeline failures
at their source. This module is the local stand-in for that Airflow
layer — it runs the existing pipeline steps (contracts/load, quality
checks, dbt-style marts, reconciliation, BI dataset publish) as a
dependency-ordered DAG with retries, downstream skips on failure,
and a run log. It does not claim to be Airflow: the production DAG
would be the same task graph expressed in Airflow operators against
Snowflake; here SQLite is the warehouse and the runner is plain
Python, so the graph, the retry/skip rules and the gate behaviour
can be tested end to end.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

from src.bi_datasets import prepare_bi_datasets
from src.loader import load_reference_data, load_usage_events
from src.marts import build_marts
from src.quality import run_all_checks
from src.reconciliation import (
    build_lineage_manifest,
    init_audit_log,
    reconcile_marts,
    reconcile_source_to_target,
    write_audit,
)

TaskFn = Callable[[dict], dict]

DAG_DDL = """
CREATE TABLE IF NOT EXISTS dag_run_log (
    dag_id     TEXT NOT NULL,
    run_id     TEXT NOT NULL,
    task_name  TEXT NOT NULL,
    status     TEXT NOT NULL,  -- SUCCESS, FAILED, SKIPPED
    attempts   INTEGER NOT NULL,
    error      TEXT,
    recorded_at TEXT NOT NULL,
    PRIMARY KEY (dag_id, run_id, task_name)
);
"""


@dataclass
class Task:
    """One DAG node: a named step, its function, its dependencies.

    ``func`` takes the shared run ``context`` dict and returns a
    summary dict. ``retries`` is the number of extra attempts after
    the first failure (Airflow ``retries`` semantics).
    """

    name: str
    func: TaskFn
    depends_on: list[str] = field(default_factory=list)
    retries: int = 1


def topological_order(tasks: list[Task]) -> list[Task]:
    """Order tasks so every dependency runs first (Kahn's algorithm)."""
    by_name = {t.name: t for t in tasks}
    if len(by_name) != len(tasks):
        raise ValueError("duplicate task name in DAG")
    for t in tasks:
        for dep in t.depends_on:
            if dep not in by_name:
                raise ValueError(f"task {t.name!r} depends on unknown task {dep!r}")
    remaining = {t.name: set(t.depends_on) for t in tasks}
    ordered: list[Task] = []
    while remaining:
        ready = sorted(n for n, deps in remaining.items() if not deps)
        if not ready:
            raise ValueError(f"cycle in DAG dependencies: {sorted(remaining)}")
        for name in ready:
            ordered.append(by_name[name])
            del remaining[name]
            for deps in remaining.values():
                deps.discard(name)
    return ordered


def run_dag(tasks: list[Task], context: dict | None = None,
            dag_id: str = "analytics_warehouse",
            run_id: str | None = None) -> dict:
    """Run a task list in dependency order.

    A task that raises is retried ``retries`` times; if it still
    fails, its downstream tasks are SKIPPED (never run on bad data)
    and the run is marked failed. Every task outcome is recorded in
    ``dag_run_log`` when ``context`` carries a ``conn``.
    Returns a run report: {dag_id, run_id, success, tasks: {name:
    {status, attempts, error, result}}}.
    """
    ctx = dict(context or {})
    run_id = run_id or datetime.now(timezone.utc).isoformat()
    ordered = topological_order(tasks)
    conn = ctx.get("conn")
    if conn is not None:
        conn.executescript(DAG_DDL)
        conn.commit()
    report: dict = {"dag_id": dag_id, "run_id": run_id,
                    "success": True, "tasks": {}}
    failed: set[str] = set()
    for task in ordered:
        if any(d in failed for d in task.depends_on):
            report["tasks"][task.name] = {
                "status": "SKIPPED", "attempts": 0,
                "error": "skipped: upstream task failed", "result": None}
            _log_task(conn, dag_id, run_id, task.name, "SKIPPED", 0,
                      "skipped: upstream task failed")
            continue
        attempts = 0
        error: str | None = None
        result: dict | None = None
        while attempts <= task.retries:
            attempts += 1
            try:
                result = task.func(ctx)
                error = None
                break
            except Exception as exc:  # noqa: BLE001 - retried, then reported
                error = f"{type(exc).__name__}: {exc}"
        status = "SUCCESS" if error is None else "FAILED"
        if error is not None:
            failed.add(task.name)
            report["success"] = False
        report["tasks"][task.name] = {
            "status": status, "attempts": attempts,
            "error": error, "result": result}
        _log_task(conn, dag_id, run_id, task.name, status, attempts, error)
    return report


def _log_task(conn: sqlite3.Connection | None, dag_id: str, run_id: str,
              task_name: str, status: str, attempts: int,
              error: str | None) -> None:
    if conn is None:
        return
    conn.execute(
        "INSERT OR REPLACE INTO dag_run_log"
        " (dag_id, run_id, task_name, status, attempts, error, recorded_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (dag_id, run_id, task_name, status, attempts, error,
         datetime.now(timezone.utc).isoformat()))
    conn.commit()


# --- Warehouse task functions (each takes the shared context) ---

def _t_load_reference(ctx: dict) -> dict:
    summary, quarantined = load_reference_data(
        ctx["conn"], ctx["accounts"], ctx["regions"])
    return {"summary": summary, "quarantined": quarantined}


def _t_load_usage(ctx: dict) -> dict:
    summary, quarantined = load_usage_events(
        ctx["conn"], ctx["events"], ctx["batch_id"])
    return {"summary": summary, "quarantined": quarantined}


def _t_quality_checks(ctx: dict) -> dict:
    """Quality gate: a failed check raises, so no mart is built on bad data."""
    checks = run_all_checks(ctx["conn"], run_date=ctx["run_date"])
    ctx["checks"] = checks
    failed = [c for c in checks if not c["passed"]]
    if failed:
        names = ", ".join(c["name"] for c in failed)
        raise RuntimeError(f"data quality gate failed: {names}")
    return {"checks": checks}


def _t_build_marts(ctx: dict) -> dict:
    counts = build_marts(ctx["conn"], ctx["checks"], ctx["run_date"])
    return {"mart_row_counts": counts}


def _t_reconcile(ctx: dict) -> dict:
    source_rec = reconcile_source_to_target(
        ctx["conn"], ctx["events"], ctx["batch_id"])
    mart_rec = reconcile_marts(ctx["conn"])
    if not source_rec["passed"] or not mart_rec["passed"]:
        raise RuntimeError(
            "reconciliation failed: "
            f"source_to_target={source_rec['passed']} "
            f"marts={mart_rec['passed']}")
    lineage = build_lineage_manifest(ctx["conn"], ctx["batch_id"])
    ctx["lineage"] = lineage
    return {"source_to_target": source_rec, "marts": mart_rec,
            "lineage": lineage}


def _t_publish_bi_datasets(ctx: dict) -> dict:
    datasets = prepare_bi_datasets(ctx["conn"], ctx["run_date"])
    ctx["bi_datasets"] = datasets
    return {"datasets": datasets}


def build_warehouse_dag(conn: sqlite3.Connection, accounts: list[dict],
                        regions: list[dict], events: list[dict],
                        batch_id: str, run_date: str) -> list[Task]:
    """The full warehouse pipeline as a DAG task list.

    load_reference_data -> load_usage_events -> quality_checks (gate)
    -> build_marts -> reconcile -> publish_bi_datasets. The quality
    gate and the reconciliation step raise on failure, so marts and
    BI datasets are never published from data that failed checks.
    Returns the task list; the caller passes the shared ``context``
    dict (built by :func:`warehouse_context`) to :func:`run_dag`.
    """
    return [
        Task("load_reference_data", _t_load_reference),
        Task("load_usage_events", _t_load_usage,
             depends_on=["load_reference_data"]),
        Task("quality_checks", _t_quality_checks,
             depends_on=["load_usage_events"]),
        Task("build_marts", _t_build_marts,
             depends_on=["quality_checks"]),
        Task("reconcile", _t_reconcile, depends_on=["build_marts"]),
        Task("publish_bi_datasets", _t_publish_bi_datasets,
             depends_on=["reconcile"]),
    ]


def warehouse_context(conn: sqlite3.Connection, accounts: list[dict],
                      regions: list[dict], events: list[dict],
                      batch_id: str, run_date: str) -> dict:
    """The shared context every warehouse DAG task reads and writes."""
    return {"conn": conn, "accounts": accounts, "regions": regions,
            "events": events, "batch_id": batch_id, "run_date": run_date}


def run_warehouse_dag(conn: sqlite3.Connection, accounts: list[dict],
                      regions: list[dict], events: list[dict],
                      batch_id: str, run_date: str) -> dict:
    """Run the warehouse DAG end to end; also writes audit_log rows."""
    init_audit_log(conn)
    tasks = build_warehouse_dag(conn, accounts, regions, events,
                                batch_id, run_date)
    ctx = warehouse_context(conn, accounts, regions, events,
                            batch_id, run_date)
    report = run_dag(tasks, ctx, dag_id="analytics_warehouse",
                     run_id=batch_id)
    for name, outcome in report["tasks"].items():
        result = outcome["result"] or {}
        summary = result.get("summary") or {}
        rows = summary.get("facts_inserted", 0) if isinstance(summary, dict) else 0
        write_audit(conn, batch_id, f"dag:{name}", outcome["status"],
                    rows, outcome["error"] or "ok")
    return report
