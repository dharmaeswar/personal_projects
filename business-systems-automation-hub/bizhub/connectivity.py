"""Data connectivity and monitoring: Dataverse store, gateway, dashboard.

The JD's data surface: maintain and optimize data connectivity through
Dataverse and gateway management, and monitor automation performance
using Power BI dashboards and admin flows. This module models that
surface in standard-library Python over synthetic tables — no real
Dataverse, gateway, or Power BI service is called.
"""

from __future__ import annotations


class DataverseStore:
    """A Dataverse-shaped table store: named tables, typed rows, audit."""

    def __init__(self):
        self.tables = {}  # table name -> {row id: row dict}
        self.audit = []

    def create_table(self, name, columns):
        if name in self.tables:
            raise ValueError(f"table {name!r} already exists")
        self.tables[name] = {"columns": list(columns), "rows": {}}
        return True

    def insert(self, table, row_id, row):
        tbl = self.tables[table]
        unknown = sorted(set(row) - set(tbl["columns"]))
        if unknown:
            raise ValueError(f"unknown columns for {table}: {', '.join(unknown)}")
        tbl["rows"][row_id] = dict(row)
        self.audit.append({"action": "insert", "table": table, "row": row_id})
        return True

    def query(self, table, where=None):
        """Return rows matching every (column, value) in `where`."""
        rows = self.tables[table]["rows"]
        if not where:
            return [dict(r) for r in rows.values()]
        return [
            dict(r)
            for r in rows.values()
            if all(r.get(k) == v for k, v in where.items())
        ]

    def update(self, table, row_id, changes):
        tbl = self.tables[table]
        if row_id not in tbl["rows"]:
            raise KeyError(f"row {row_id!r} not in {table}")
        tbl["rows"][row_id].update(changes)
        self.audit.append({"action": "update", "table": table, "row": row_id})
        return True


def build_demo_store():
    """Seeded demo store: an automation-run table the dashboard reads."""
    store = DataverseStore()
    store.create_table("automation_runs", ["flow", "status", "duration_s", "owner"])
    seed = [
        ("run-001", {"flow": "invoice-submission", "status": "COMPLETED", "duration_s": 42, "owner": "ops"}),
        ("run-002", {"flow": "invoice-submission", "status": "COMPLETED", "duration_s": 38, "owner": "ops"}),
        ("run-003", {"flow": "invoice-submission", "status": "FAILED", "duration_s": 120, "owner": "ops"}),
        ("run-004", {"flow": "onboarding", "status": "COMPLETED", "duration_s": 65, "owner": "hr"}),
        ("run-005", {"flow": "onboarding", "status": "COMPLETED", "duration_s": 71, "owner": "hr"}),
    ]
    for row_id, row in seed:
        store.insert("automation_runs", row_id, row)
    return store


class Dashboard:
    """A Power BI-shaped summary over the automation-run table."""

    def __init__(self, store):
        self.store = store

    def summary(self):
        runs = self.store.query("automation_runs")
        total = len(runs)
        failed = [r for r in runs if r["status"] == "FAILED"]
        completed = [r for r in runs if r["status"] == "COMPLETED"]
        by_flow = {}
        for r in runs:
            by_flow.setdefault(r["flow"], {"runs": 0, "failed": 0})
            by_flow[r["flow"]]["runs"] += 1
            if r["status"] == "FAILED":
                by_flow[r["flow"]]["failed"] += 1
        avg_duration = (
            round(sum(r["duration_s"] for r in completed) / len(completed), 1)
            if completed
            else 0.0
        )
        return {
            "total_runs": total,
            "completed": len(completed),
            "failed": len(failed),
            "success_rate": round(len(completed) / total * 100, 1) if total else 0.0,
            "avg_duration_s": avg_duration,
            "by_flow": by_flow,
        }

    def top_failures(self, limit=5):
        failed = self.store.query("automation_runs", where={"status": "FAILED"})
        return failed[:limit]
