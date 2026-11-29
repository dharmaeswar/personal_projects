from datetime import datetime, timedelta

import pytest

from data_platform_operations.health import PipelineRun, pipeline_health, sla_breaches


def _run(pipeline, i, status, minutes, sla=60):
    start = datetime(2026, 11, 29, 6, 0) + timedelta(hours=i)
    return PipelineRun(
        pipeline=pipeline, run_id=f"{pipeline}-{i}", started_at=start,
        finished_at=start + timedelta(minutes=minutes), status=status,
        sla_minutes=sla,
    )


def test_healthy_when_all_runs_succeed_within_sla():
    runs = [_run("p", i, "succeeded", 30) for i in range(3)]
    h = pipeline_health(runs)
    assert h["status"] == "healthy"
    assert h["success_rate"] == 1.0


def test_degraded_on_any_failure():
    runs = [_run("p", 0, "succeeded", 30), _run("p", 1, "failed", 10)]
    assert pipeline_health(runs)["status"] == "degraded"
    assert pipeline_health(runs)["failures"] == 1


def test_degraded_on_sla_breach_even_when_run_succeeded():
    runs = [_run("p", 0, "succeeded", 90, sla=60)]
    h = pipeline_health(runs)
    assert h["status"] == "degraded"
    assert h["sla_breaches"] == 1


def test_unknown_when_no_history():
    assert pipeline_health([])["status"] == "unknown"


def test_sla_breaches_lists_only_breaches_oldest_first():
    runs = [
        _run("p", 0, "succeeded", 90, sla=60),
        _run("p", 1, "succeeded", 30, sla=60),
        _run("p", 2, "failed", 120, sla=60),
    ]
    breaches = sla_breaches(runs)
    assert [r.run_id for r in breaches] == ["p-0", "p-2"]


def test_run_duration_and_breach_flag():
    run = _run("p", 0, "succeeded", 61, sla=60)
    assert run.duration_minutes == 61
    assert run.breached_sla is True
    assert _run("p", 0, "succeeded", 60, sla=60).breached_sla is False
