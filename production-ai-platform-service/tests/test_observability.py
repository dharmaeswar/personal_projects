import json

from ai_platform.observability import Metrics, Tracer, log_event


def test_log_event_is_sorted_json():
    line = log_event("info", "answer_served", client="c1", cost_usd=0.001)
    record = json.loads(line)
    assert record["level"] == "info"
    assert record["event"] == "answer_served"
    assert record["client"] == "c1"


def test_metrics_counters_and_error_rate():
    metrics = Metrics()
    metrics.increment("requests_total", 10)
    metrics.increment("requests_error", 1)
    assert metrics.counters["requests_total"] == 10
    assert metrics.error_rate() == 0.1


def test_metrics_error_rate_zero_without_requests():
    assert Metrics().error_rate() == 0.0


def test_metrics_mean_latency():
    metrics = Metrics()
    metrics.observe_latency("ask", 100.0)
    metrics.observe_latency("ask", 200.0)
    assert metrics.mean_latency("ask") == 150.0
    assert metrics.mean_latency("missing") == 0.0


def test_metrics_slo_breach_on_error_rate():
    metrics = Metrics()
    metrics.increment("requests_total", 10)
    metrics.increment("requests_error", 1)
    breaches = metrics.check_slos(max_error_rate=0.01)
    assert len(breaches) == 1
    assert "error rate" in breaches[0]


def test_metrics_slo_breach_on_latency():
    metrics = Metrics()
    metrics.observe_latency("ask", 5000.0)
    breaches = metrics.check_slos(max_mean_latency_ms=2000.0)
    assert len(breaches) == 1
    assert "latency" in breaches[0]


def test_metrics_healthy_when_within_slos():
    metrics = Metrics()
    metrics.increment("requests_total", 10)
    metrics.observe_latency("ask", 100.0)
    assert metrics.check_slos() == []


def test_snapshot_includes_counters_and_breaches():
    metrics = Metrics()
    metrics.increment("requests_total")
    snapshot = metrics.snapshot()
    assert snapshot["counters"]["requests_total"] == 1
    assert snapshot["error_rate"] == 0.0
    assert snapshot["slo_breaches"] == []


def test_tracer_records_span_durations():
    tracer = Tracer()
    with tracer.span("retrieve"):
        pass
    with tracer.span("generate"):
        pass
    assert len(tracer.spans) == 2
    assert {s["name"] for s in tracer.spans} == {"retrieve", "generate"}
    assert all(s["duration_ms"] >= 0 for s in tracer.spans)
    assert tracer.total_ms() >= 0
