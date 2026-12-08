"""Data observability: freshness, volume, schema drift, and pipeline health.

Implements the end-to-end data-observability capability the U.S. Bank
Sr. Data Governance Platform Engineer role asks for: monitoring system
performance, optimizing pipelines, and diagnosing job failures and
performance bottlenecks across hybrid / multi-cloud data environments.

Local simulation, standard library only: pipeline runs are in-memory
records (job, dataset, rows, timestamps, schema, status). There is no
real orchestrator, metrics store, or pager here. The point is the check
logic — freshness against an SLA, volume against an expected band,
schema drift against a registered column set, and a health score with
severity-ranked alerts — tested end to end.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Sequence, Tuple

# Health-score weights: each failed check costs its weight out of 100.
WEIGHT_FRESHNESS = 40
WEIGHT_VOLUME = 25
WEIGHT_SCHEMA = 25
WEIGHT_FAILURES = 10

# Alert severities, worst first.
SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}


@dataclass(frozen=True)
class PipelineRun:
    """One pipeline execution as the monitor sees it."""

    job: str
    dataset: str
    system: str
    rows: int
    started_at: datetime
    finished_at: datetime
    status: str  # "succeeded" or "failed"
    columns: Tuple[str, ...] = ()

    @property
    def duration_seconds(self) -> float:
        return (self.finished_at - self.started_at).total_seconds()


@dataclass
class DatasetSLA:
    """What 'healthy' means for one dataset."""

    dataset: str
    max_freshness_hours: float
    expected_rows_min: int
    expected_rows_max: int
    expected_columns: Tuple[str, ...] = ()


@dataclass
class CheckResult:
    """One check on one dataset: pass/fail, detail, and alert severity."""

    dataset: str
    check: str  # freshness | volume | schema | failures
    passed: bool
    detail: str
    severity: str = "info"  # critical | warning | info


class ObservabilityMonitor:
    """Evaluates pipeline runs against registered dataset SLAs."""

    def __init__(self) -> None:
        self._slas: Dict[str, DatasetSLA] = {}

    def register_sla(self, sla: DatasetSLA) -> None:
        self._slas[sla.dataset] = sla

    def evaluate(self, runs: Sequence[PipelineRun],
                 now: datetime) -> Dict[str, object]:
        """Check every registered dataset; returns per-dataset results."""
        results: Dict[str, Dict[str, object]] = {}
        for name in sorted(self._slas):
            sla = self._slas[name]
            dataset_runs = [r for r in runs if r.dataset == name]
            checks = self._check_dataset(sla, dataset_runs, now)
            failed_weight = sum(
                {"freshness": WEIGHT_FRESHNESS, "volume": WEIGHT_VOLUME,
                 "schema": WEIGHT_SCHEMA, "failures": WEIGHT_FAILURES}[c.check]
                for c in checks if not c.passed
            )
            results[name] = {
                "checks": [
                    {"check": c.check, "passed": c.passed, "detail": c.detail,
                     "severity": c.severity}
                    for c in checks
                ],
                "health_score": max(0, 100 - failed_weight),
                "run_count": len(dataset_runs),
            }
        return results

    def alerts(self, evaluation: Dict[str, object]) -> List[Dict[str, str]]:
        """Severity-ranked alerts from an evaluation (critical first)."""
        out: List[Dict[str, str]] = []
        for name, result in evaluation.items():
            for check in result["checks"]:  # type: ignore[union-attr]
                if not check["passed"]:
                    out.append({
                        "dataset": name,
                        "check": check["check"],
                        "severity": check["severity"],
                        "detail": check["detail"],
                    })
        out.sort(key=lambda a: (SEVERITY_ORDER[a["severity"]], a["dataset"], a["check"]))
        return out

    def _check_dataset(self, sla: DatasetSLA, runs: List[PipelineRun],
                       now: datetime) -> List[CheckResult]:
        checks: List[CheckResult] = []
        succeeded = [r for r in runs if r.status == "succeeded"]
        failed = [r for r in runs if r.status != "succeeded"]

        # Freshness: the latest successful run must be within the SLA.
        if not succeeded:
            checks.append(CheckResult(
                sla.dataset, "freshness", False,
                "no successful run on record", "critical"))
        else:
            latest = max(r.finished_at for r in succeeded)
            age_hours = (now - latest).total_seconds() / 3600.0
            checks.append(CheckResult(
                sla.dataset, "freshness", age_hours <= sla.max_freshness_hours,
                f"latest successful run {age_hours:.1f}h ago "
                f"(SLA {sla.max_freshness_hours:.0f}h)",
                "critical" if age_hours > sla.max_freshness_hours else "info"))

        # Volume: the latest successful run's row count inside the band.
        if succeeded:
            latest_run = max(succeeded, key=lambda r: r.finished_at)
            in_band = sla.expected_rows_min <= latest_run.rows <= sla.expected_rows_max
            checks.append(CheckResult(
                sla.dataset, "volume", in_band,
                f"latest run {latest_run.rows} rows "
                f"(expected {sla.expected_rows_min}-{sla.expected_rows_max})",
                "warning" if not in_band else "info"))

        # Schema drift: latest run's columns must match the registered set.
        if succeeded and sla.expected_columns:
            latest_run = max(succeeded, key=lambda r: r.finished_at)
            actual = set(latest_run.columns)
            expected = set(sla.expected_columns)
            added, removed = sorted(actual - expected), sorted(expected - actual)
            checks.append(CheckResult(
                sla.dataset, "schema", not added and not removed,
                f"columns added: {added or 'none'}; removed: {removed or 'none'}",
                "warning" if added or removed else "info"))

        # Failures: any failed run in the window counts against health.
        checks.append(CheckResult(
            sla.dataset, "failures", not failed,
            f"{len(failed)} failed run(s) of {len(runs)}" if failed
            else f"0 failed runs of {len(runs)}",
            "warning" if failed else "info"))
        return checks
