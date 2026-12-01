"""Tests for metrics, Prometheus exposition, and resilience helpers."""

import time

from dlp.metrics import Metrics
from dlp.resilience import CircuitBreaker, TimeoutBudget


def test_metrics_count_actions_and_latency():
    metrics = Metrics()
    metrics.record("upload", "ALLOW", 0, 1.5)
    metrics.record("upload", "BLOCK", 2, 3.0)
    metrics.record("download", "REDACT", 1, 2.0)
    summary = metrics.summary()
    assert summary["requests_total"] == 3
    assert summary["by_action"] == {"ALLOW": 1, "BLOCK": 1, "REDACT": 1}
    assert summary["findings_total"] == 3
    stats = summary["latency_ms"]
    assert stats["count"] == 3
    assert stats["p50_ms"] == 2.0
    assert stats["max_ms"] == 3.0


def test_prometheus_text_has_counters():
    metrics = Metrics()
    metrics.record("upload", "BLOCK", 1, 1.0)
    text = metrics.render_prometheus()
    assert "dlp_requests_total 1" in text
    assert 'dlp_requests_by_action{action="BLOCK"} 1' in text
    assert "dlp_findings_total 1" in text
    assert "dlp_latency_ms_p95" in text


def test_empty_metrics_render_zeros():
    metrics = Metrics()
    text = metrics.render_prometheus()
    assert "dlp_requests_total 0" in text
    assert metrics.latency_stats()["count"] == 0


def test_circuit_breaker_opens_after_threshold():
    breaker = CircuitBreaker("test", failure_threshold=2, reset_seconds=60)

    def boom():
        raise RuntimeError("classifier down")

    for _ in range(2):
        try:
            breaker.call(boom)
        except RuntimeError:
            pass
    assert breaker.state == "open"
    try:
        breaker.call(lambda: "ok")
    except RuntimeError as exc:
        assert "is open" in str(exc)
    else:
        raise AssertionError("open breaker let a call through")


def test_circuit_breaker_recovers_after_reset():
    breaker = CircuitBreaker("test", failure_threshold=1, reset_seconds=0.05)

    def boom():
        raise RuntimeError("down")

    try:
        breaker.call(boom)
    except RuntimeError:
        pass
    assert breaker.state == "open"
    time.sleep(0.08)
    assert breaker.state == "half-open"
    assert breaker.call(lambda: "ok") == "ok"
    assert breaker.state == "closed"


def test_timeout_budget_expires():
    budget = TimeoutBudget(50)
    assert not budget.expired()
    assert budget.remaining_ms() > 0
    time.sleep(0.06)
    assert budget.expired()
    assert budget.remaining_ms() == 0.0
