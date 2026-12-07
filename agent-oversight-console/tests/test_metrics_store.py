"""Tests for metrics readout and the task store."""

import json
import os

from oversight_console.metrics import usage_readout
from oversight_console.runtime import run_batch
from oversight_console.store import TaskStore


def test_usage_readout_totals():
    tasks = run_batch("vendor-onboarding", 10, seed=4)
    readout = usage_readout(tasks)
    assert readout["tasks_run"] == 10
    assert readout["tasks_completed"] == sum(
        t["status"] == "done" for t in tasks)
    assert readout["total_steps"] == sum(len(t["steps"]) for t in tasks)
    assert readout["total_tokens"] == sum(t["total_tokens"] for t in tasks)
    assert readout["total_cost_usd"] == round(
        sum(t["cost_usd"] for t in tasks), 4)
    assert len(readout["per_task"]) == 10
    assert readout["per_task"][0]["task_id"] == tasks[0]["task_id"]


def test_usage_readout_empty():
    readout = usage_readout([])
    assert readout["tasks_run"] == 0
    assert readout["success_rate"] == 0.0
    assert readout["per_task"] == []


def test_store_round_trip(tmp_path):
    path = os.path.join(str(tmp_path), "tasks.json")
    store = TaskStore(path)
    tasks = run_batch("research-brief", 3, seed=9)
    store.add_many(tasks)
    assert len(store.all()) == 3
    assert store.get("research-brief-2")["template"] == "research-brief"
    assert store.get("missing") is None

    # Reopened from disk, the same tasks are there.
    reopened = TaskStore(path)
    assert [t["task_id"] for t in reopened.all()] == [
        t["task_id"] for t in tasks]
    with open(path, encoding="utf-8") as f:
        assert len(json.load(f)) == 3
