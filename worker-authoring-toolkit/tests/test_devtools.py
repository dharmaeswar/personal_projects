"""Tests for metrics, the local dev server, the test harness, and CI."""

from workbench.devtools import (LocalDevServer, generate_ci, run_test_suite)
from workbench.frameworks import FetchAdapter, Response
from workbench.metrics import Metrics


def _server():
    def handler(request):
        if request.path == "/health":
            return Response(status=200, body="ok")
        if request.path == "/boom":
            raise RuntimeError("kaboom")
        return Response(status=404, body="not found")

    return LocalDevServer(FetchAdapter(handler))


def test_metrics_percentiles():
    m = Metrics()
    for d in (10, 20, 30, 40, 50, 60, 70, 80, 90, 100):
        m.record(d, 200)
    s = m.summary()
    assert s["total"] == 10
    assert s["p50_ms"] == 50
    assert s["p95_ms"] == 100
    assert s["max_ms"] == 100
    assert s["error_rate"] == 0.0


def test_metrics_error_and_cold_rates():
    m = Metrics()
    m.record(5, 200, cold_start=True)
    m.record(7, 500)
    m.record(9, 200)
    s = m.summary()
    assert s["errors"] == 1
    assert s["error_rate"] == round(1 / 3, 4)
    assert s["cold_start_rate"] == round(1 / 3, 4)


def test_metrics_empty_summary():
    s = Metrics().summary()
    assert s["total"] == 0 and s["p50_ms"] is None


def test_dev_server_records_metrics_and_cold_start():
    server = _server()
    server.dispatch("GET", "/health")
    server.dispatch("GET", "/health")
    s = server.metrics.summary()
    assert s["total"] == 2
    assert s["cold_starts"] == 1
    assert s["cold_start_rate"] == 0.5


def test_dev_server_turns_handler_exception_into_500():
    server = _server()
    resp = server.dispatch("GET", "/boom")
    assert resp.status == 500
    assert server.metrics.summary()["errors"] == 1


def test_test_suite_pass_and_fail():
    server = _server()
    result = run_test_suite(server, [
        {"name": "health", "method": "GET", "path": "/health",
         "expect_status": 200, "expect_body": "ok"},
        {"name": "wrong body", "method": "GET", "path": "/health",
         "expect_status": 200, "expect_body": "nope"},
        {"name": "missing", "method": "GET", "path": "/x",
         "expect_status": 404},
    ])
    assert result["total"] == 3
    assert result["passed"] == 2
    assert result["failed"] == 1
    failed = [r for r in result["results"] if not r["passed"]][0]
    assert "body" in failed["problems"][0]


def test_test_suite_json_expectation():
    def handler(request):
        return Response(status=200, body='{"id": 7}')

    server = LocalDevServer(FetchAdapter(handler))
    result = run_test_suite(server, [
        {"name": "json", "method": "GET", "path": "/u",
         "expect_json": {"id": 7}},
    ])
    assert result["passed"] == 1


def test_ci_generation_contains_stages():
    text, errors = generate_ci("worker.toml", ["install", "build", "test", "deploy"])
    assert errors == []
    assert "npm ci" in text
    assert "Bundle worker" in text
    assert "Run worker tests" in text
    assert "Deploy worker" in text
    assert "manual approval" in text


def test_ci_unknown_stage_is_error():
    text, errors = generate_ci("worker.toml", ["launch"])
    assert text is None
    assert any("launch" in e for e in errors)
