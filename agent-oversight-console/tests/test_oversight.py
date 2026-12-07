"""Tests for sampled oversight and the Wilson interval."""

import pytest

from oversight_console.oversight import (
    review_summary,
    sample_steps,
    wilson_interval,
)
from oversight_console.runtime import run_task


def _task_with_steps(n, stalled_idx):
    steps = [
        {"name": f"step-{i}", "tool": "draft",
         "status": "stalled" if i in stalled_idx else "done",
         "stall_reason": "tool_failure" if i in stalled_idx else None,
         "retried": False, "latency_s": 1.0, "tokens": 1000}
        for i in range(n)
    ]
    return {"task_id": "t1", "template": "research-brief", "steps": steps}


def test_sample_steps_deterministic_and_bounded():
    steps = [None] * 50
    a = sample_steps(steps, rate=0.2, seed=5)
    b = sample_steps(steps, rate=0.2, seed=5)
    assert a == b
    assert all(0 <= i < 50 for i in a)
    assert len(a) == len(set(a))


def test_sample_steps_rejects_bad_rate():
    with pytest.raises(ValueError):
        sample_steps([None] * 10, rate=0)
    with pytest.raises(ValueError):
        sample_steps([None] * 10, rate=1.5)


def test_wilson_interval_basics():
    low, high = wilson_interval(0, 100)
    assert low == 0.0 and 0 < high < 0.1
    low, high = wilson_interval(50, 100)
    assert low < 0.5 < high
    assert wilson_interval(0, 0) == (0.0, 0.0)


def test_review_summary_counts_and_ci():
    task = _task_with_steps(20, stalled_idx={3, 7})
    summary = review_summary(task, rate=1.0, seed=0)
    assert summary["steps_total"] == 20
    assert summary["steps_reviewed"] == 20
    assert summary["errors_found"] == 2
    assert summary["true_error_rate"] == 0.1
    assert summary["review_burden_saved_pct"] == 0.0
    low, high = summary["estimated_error_rate_ci"]
    assert low <= 0.1 <= high


def test_review_summary_saves_burden():
    task = run_task("t1", "research-brief", seed=1)
    summary = review_summary(task, rate=0.2, seed=2)
    assert summary["steps_reviewed"] < summary["steps_total"]
    assert summary["review_burden_saved_pct"] > 0
    assert 0.0 <= summary["sampled_error_rate"] <= 1.0
