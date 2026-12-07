"""Tests for stall diagnostics and before/after comparison."""

from oversight_console.diagnostics import (
    aggregate_stalls,
    compare_runs,
    success_rate,
)
from oversight_console.runtime import run_batch


def _tasks():
    return run_batch("research-brief", 40, seed=0)


def test_aggregate_stalls_counts():
    result = aggregate_stalls(_tasks())
    assert result["tasks"] == 40
    assert result["total_stalls"] == sum(result["stalls_by_reason"].values())
    assert result["stalled_tasks"] <= result["tasks"]
    if result["total_stalls"]:
        assert result["top_reason"] in result["stalls_by_reason"]
        assert 0 < result["top_reason_share"] <= 1.0


def test_aggregate_stalls_empty():
    result = aggregate_stalls([])
    assert result == {"tasks": 0, "stalled_tasks": 0, "total_stalls": 0,
                      "stalls_by_reason": {}, "top_reason": None,
                      "top_reason_share": 0.0}


def test_success_rate():
    tasks = _tasks()
    done = sum(1 for t in tasks if t["status"] == "done")
    assert success_rate(tasks) == round(done / len(tasks), 3)
    assert success_rate([]) == 0.0


def test_compare_runs_measures_improvement():
    before = run_batch("quarterly-report", 60, seed=0)
    after = run_batch("quarterly-report", 60, seed=0, fixed=True)
    result = compare_runs(before, after)
    assert result["tasks_before"] == 60 and result["tasks_after"] == 60
    assert result["improvement_points"] == round(
        result["success_rate_after"] - result["success_rate_before"], 3)
    assert result["improved"] is True
    assert result["improvement_points"] > 0
