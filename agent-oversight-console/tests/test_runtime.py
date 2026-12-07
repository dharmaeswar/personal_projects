"""Tests for the agent runtime."""

import pytest

from oversight_console.runtime import TASK_TEMPLATES, run_batch, run_task


def test_run_task_is_deterministic():
    a = run_task("t1", "research-brief", seed=7)
    b = run_task("t1", "research-brief", seed=7)
    assert a == b


def test_run_task_unknown_template():
    with pytest.raises(ValueError):
        run_task("t1", "not-a-template", seed=0)


def test_task_shape_and_totals():
    task = run_task("t1", "vendor-onboarding", seed=3)
    assert task["task_id"] == "t1"
    assert task["template"] == "vendor-onboarding"
    assert task["status"] in ("done", "failed")
    assert task["total_tokens"] == sum(s["tokens"] for s in task["steps"])
    assert task["total_latency_s"] == round(
        sum(s["latency_s"] for s in task["steps"]), 2)
    assert task["cost_usd"] == round(task["total_tokens"] * 0.000005, 4)
    for step in task["steps"]:
        assert step["tool"] in ("search", "read_doc", "draft", "verify", "publish")
        assert step["status"] in ("done", "stalled")
        if step["status"] == "done":
            assert step["stall_reason"] is None


def test_failed_task_stops_at_failed_step():
    found = None
    for seed in range(200):
        task = run_task("t1", "quarterly-report", seed=seed)
        if task["status"] == "failed":
            found = task
            break
    assert found is not None
    assert found["failed_at"] == found["steps"][-1]["name"]
    assert found["steps"][-1]["status"] == "stalled"
    assert len(found["steps"]) < len(TASK_TEMPLATES["quarterly-report"]) + 1


def test_fixed_run_succeeds_more_often():
    before = run_batch("research-brief", 60, seed=0)
    after = run_batch("research-brief", 60, seed=0, fixed=True)
    rate_before = sum(t["status"] == "done" for t in before) / len(before)
    rate_after = sum(t["status"] == "done" for t in after) / len(after)
    assert rate_after >= rate_before


def test_run_batch_ids_and_count():
    batch = run_batch("vendor-onboarding", 5, seed=11)
    assert len(batch) == 5
    assert [t["task_id"] for t in batch] == [f"vendor-onboarding-{i}" for i in range(1, 6)]
