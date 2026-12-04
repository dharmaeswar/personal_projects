"""Tests for perfload.metrics: percentiles and run summaries."""

from perfload.metrics import percentile, summarize


def _samples(latencies, statuses=None):
    return [
        {"latency_ms": ms, "status": (statuses or [200] * len(latencies))[i],
         "ok": True}
        for i, ms in enumerate(latencies)
    ]


def test_percentile_nearest_rank():
    values = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
    assert percentile(values, 50) == 50
    assert percentile(values, 95) == 100
    assert percentile(values, 90) == 90
    assert percentile(values, 0) == 10
    assert percentile(values, 100) == 100


def test_percentile_empty_returns_none():
    assert percentile([], 95) is None


def test_summarize_counts_and_percentiles():
    samples = _samples([10, 20, 30, 40, 50, 60, 70, 80, 90, 100])
    summary = summarize(samples, duration_s=10.0)
    assert summary["total_requests"] == 10
    assert summary["successful_requests"] == 10
    assert summary["failed_requests"] == 0
    assert summary["error_rate_pct"] == 0.0
    assert summary["p50_ms"] == 50
    assert summary["p95_ms"] == 100
    assert summary["mean_latency_ms"] == 55.0
    assert summary["throughput_rps"] == 1.0
    assert summary["status_counts"] == {"200": 10}


def test_summarize_error_rate_and_statuses():
    samples = [
        {"latency_ms": 10, "status": 200, "ok": True},
        {"latency_ms": 20, "status": 200, "ok": True},
        {"latency_ms": 0, "status": 500, "ok": False},
        {"latency_ms": 0, "status": 0, "ok": False},
    ]
    summary = summarize(samples, duration_s=2.0)
    assert summary["total_requests"] == 4
    assert summary["failed_requests"] == 2
    assert summary["error_rate_pct"] == 50.0
    assert summary["status_counts"] == {"0": 1, "200": 2, "500": 1}
    # Failed samples carry no latency, so p50 is over the two successes.
    assert summary["p50_ms"] == 10


def test_summarize_histogram_buckets():
    samples = _samples([50, 150, 300, 700, 1500, 3000])
    summary = summarize(samples, duration_s=6.0)
    assert summary["latency_histogram"] == {
        "<100ms": 1, "100-250ms": 1, "250-500ms": 1,
        "500ms-1s": 1, "1-2s": 1, ">2s": 1,
    }


def test_summarize_empty_run():
    summary = summarize([], duration_s=0.0)
    assert summary["total_requests"] == 0
    assert summary["p95_ms"] is None
    assert summary["throughput_rps"] == 0.0
