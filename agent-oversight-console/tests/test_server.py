"""Tests for the dashboard backend service (HTTP + JSON API)."""

import json
import threading
import urllib.request
import urllib.error

import pytest

from oversight_console.runtime import run_batch
from oversight_console.server import create_server
from oversight_console.store import TaskStore


@pytest.fixture()
def live_server(tmp_path):
    store = TaskStore(str(tmp_path / "tasks.json"))
    store.add_many(run_batch("research-brief", 3, seed=2))
    server = create_server(store, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    yield base, store
    server.shutdown()
    server.server_close()


def _get(base, path):
    with urllib.request.urlopen(base + path) as resp:
        return resp.status, resp.read().decode("utf-8")


def test_dashboard_html(live_server):
    base, _ = live_server
    status, body = _get(base, "/")
    assert status == 200
    assert "Agent Oversight Console" in body
    assert "/api/metrics" in body


def test_tasks_api(live_server):
    base, _ = live_server
    status, body = _get(base, "/api/tasks")
    assert status == 200
    tasks = json.loads(body)
    assert len(tasks) == 3
    assert tasks[0]["task_id"] == "research-brief-1"
    assert tasks[0]["status"] in ("done", "failed")


def test_task_detail_and_404(live_server):
    base, _ = live_server
    status, body = _get(base, "/api/tasks/research-brief-1")
    assert status == 200
    task = json.loads(body)
    assert task["steps"]
    assert "total_tokens" in task
    with pytest.raises(urllib.error.HTTPError) as exc:
        _get(base, "/api/tasks/no-such-task")
    assert exc.value.code == 404


def test_metrics_api(live_server):
    base, _ = live_server
    status, body = _get(base, "/api/metrics")
    assert status == 200
    readout = json.loads(body)
    assert readout["tasks_run"] == 3
    assert readout["total_steps"] >= 3
    assert len(readout["per_task"]) == 3


def test_review_and_diagnostics_api(live_server):
    base, _ = live_server
    status, body = _get(base, "/api/review/research-brief-1")
    assert status == 200
    review = json.loads(body)
    assert review["steps_reviewed"] <= review["steps_total"]
    assert "estimated_error_rate_ci" in review

    status, body = _get(base, "/api/diagnostics")
    assert status == 200
    diag = json.loads(body)
    assert diag["tasks"] == 3
    assert "stalls_by_reason" in diag


def test_unknown_route_404(live_server):
    base, _ = live_server
    with pytest.raises(urllib.error.HTTPError) as exc:
        _get(base, "/api/nope")
    assert exc.value.code == 404
