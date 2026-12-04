"""Sync health monitoring: runs, staleness, failures, SLA breaches.

A sync is healthy when it succeeds on schedule. This module records every
sync run, then answers the questions an on-call data engineer asks: which
syncs failed, which tables are stale against their freshness SLA, and
which connectors have not produced a good sync recently.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta


@dataclass
class SyncRun:
    connector: str
    table: str
    started_at: datetime
    finished_at: datetime
    status: str  # succeeded | failed | cancelled
    rows_synced: int = 0
    error: str | None = None

    def duration_seconds(self) -> float:
        return (self.finished_at - self.started_at).total_seconds()

    def validate(self) -> list:
        errors = []
        if self.status not in ("succeeded", "failed", "cancelled"):
            errors.append(f"unknown status {self.status!r}")
        if self.finished_at < self.started_at:
            errors.append("finished_at is before started_at")
        if self.rows_synced < 0:
            errors.append("rows_synced is negative")
        if self.status == "failed" and not self.error:
            errors.append("failed run has no error message")
        return errors


class SyncHealth:
    """The recorded sync history for the whole platform."""

    def __init__(self):
        self._runs: list = []

    def record(self, run: SyncRun) -> None:
        errors = run.validate()
        if errors:
            raise ValueError("invalid sync run: " + "; ".join(errors))
        self._runs.append(run)

    def runs(self, connector: str | None = None,
             table: str | None = None) -> list:
        out = self._runs
        if connector is not None:
            out = [r for r in out if r.connector == connector]
        if table is not None:
            out = [r for r in out if r.table == table]
        return list(out)

    def failed_runs(self, connector: str | None = None) -> list:
        return [r for r in self.runs(connector=connector)
                if r.status == "failed"]

    def failure_rate(self, connector: str, table: str) -> float:
        runs = self.runs(connector=connector, table=table)
        if not runs:
            return 0.0
        failed = sum(1 for r in runs if r.status == "failed")
        return round(failed / len(runs), 3)

    def last_successful_sync(self, connector: str,
                             table: str) -> datetime | None:
        good = [r for r in self.runs(connector=connector, table=table)
                if r.status == "succeeded"]
        if not good:
            return None
        return max(r.finished_at for r in good)

    def staleness_minutes(self, connector: str, table: str,
                          now: datetime) -> int | None:
        """Minutes since the last good sync; None when there never was one."""
        last = self.last_successful_sync(connector, table)
        if last is None:
            return None
        return int((now - last).total_seconds() / 60)

    def sla_breaches(self, sla_minutes_by_table: dict,
                     now: datetime) -> list:
        """Tables whose data is older than their freshness SLA."""
        breaches = []
        seen = {(r.connector, r.table) for r in self._runs}
        for connector, table in sorted(seen):
            sla = sla_minutes_by_table.get((connector, table))
            if sla is None:
                continue
            stale = self.staleness_minutes(connector, table, now)
            if stale is None or stale > sla:
                breaches.append({
                    "connector": connector,
                    "table": table,
                    "sla_minutes": sla,
                    "staleness_minutes": stale,
                    "status": "never synced" if stale is None else "stale",
                })
        return breaches

    def summary(self) -> dict:
        total = len(self._runs)
        failed = sum(1 for r in self._runs if r.status == "failed")
        succeeded = sum(1 for r in self._runs if r.status == "succeeded")
        return {
            "total_runs": total,
            "succeeded": succeeded,
            "failed": failed,
            "cancelled": total - succeeded - failed,
            "failure_rate": round(failed / total, 3) if total else 0.0,
        }
