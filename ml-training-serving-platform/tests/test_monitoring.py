"""Tests for performance monitoring and SLO checks."""

import pytest

from ml_platform.monitoring import ModelMonitor


def _fill(monitor, version, latencies, errors=()):
    for i, lat in enumerate(latencies):
        monitor.record(version, lat, error=(i in errors))


def test_empty_monitor_reports_zeros():
    monitor = ModelMonitor()
    assert monitor.count("v1") == 0
    stats = monitor.latency_stats("v1")
    assert stats == {"count": 0, "mean_ms": 0.0, "p50_ms": 0.0,
                     "p95_ms": 0.0, "p99_ms": 0.0}
    assert monitor.error_rate("v1") == 0.0
    assert monitor.check_slos("v1", p95_latency_ms=100,
                              max_error_rate=0.01) == []
    assert monitor.alerts == []


def test_latency_percentiles_and_mean():
    monitor = ModelMonitor()
    _fill(monitor, "v1", [float(i) for i in range(1, 101)])  # 1..100 ms
    stats = monitor.latency_stats("v1")
    assert stats["count"] == 100
    assert stats["mean_ms"] == 50.5
    assert stats["p50_ms"] == 50.0
    assert stats["p95_ms"] == 95.0
    assert stats["p99_ms"] == 99.0


def test_error_rate_counts_only_errors():
    monitor = ModelMonitor()
    _fill(monitor, "v1", [10.0] * 10, errors={0, 4})
    assert monitor.error_rate("v1") == 0.2
    assert monitor.error_rate("v2") == 0.0


def test_record_rejects_negative_latency():
    monitor = ModelMonitor()
    with pytest.raises(ValueError):
        monitor.record("v1", -1.0)


def test_window_bounds_history():
    monitor = ModelMonitor(window=5)
    _fill(monitor, "v1", [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0])
    assert monitor.count("v1") == 5  # only the last 5 kept
    assert monitor.latency_stats("v1")["p50_ms"] == 5.0


def test_versions_are_tracked_separately():
    monitor = ModelMonitor()
    _fill(monitor, "v1", [10.0] * 10)
    _fill(monitor, "v2", [200.0] * 10)
    assert monitor.latency_stats("v1")["p95_ms"] == 10.0
    assert monitor.latency_stats("v2")["p95_ms"] == 200.0
    assert monitor.error_rate("v1") == 0.0


def test_slo_breach_raises_alert_and_is_recorded():
    monitor = ModelMonitor()
    _fill(monitor, "v1", [10.0] * 90 + [500.0] * 10,
          errors={0, 1, 2, 3, 4, 5})
    alerts = monitor.check_slos("v1", p95_latency_ms=100,
                                max_error_rate=0.05)
    assert len(alerts) == 2
    by_slo = {a["slo"]: a for a in alerts}
    assert by_slo["p95_latency_ms"]["observed"] == 500.0
    assert by_slo["p95_latency_ms"]["threshold"] == 100
    assert by_slo["max_error_rate"]["observed"] == 0.06
    assert all(a["breached"] for a in alerts)
    assert monitor.alerts_for("v1") == alerts
    assert monitor.alerts_for("v2") == []


def test_slo_within_limits_raises_no_alert():
    monitor = ModelMonitor()
    _fill(monitor, "v1", [10.0] * 20)
    assert monitor.check_slos("v1", p95_latency_ms=100,
                              max_error_rate=0.05) == []
    assert monitor.alerts == []


def test_slo_thresholds_are_independent():
    monitor = ModelMonitor()
    _fill(monitor, "v1", [10.0] * 10, errors={0, 1, 2})
    # Only the error-rate SLO is breached; latency is fine.
    alerts = monitor.check_slos("v1", p95_latency_ms=100,
                                max_error_rate=0.05)
    assert len(alerts) == 1
    assert alerts[0]["slo"] == "max_error_rate"
    # Only the latency SLO is checked when the error threshold is None.
    monitor2 = ModelMonitor()
    _fill(monitor2, "v1", [10.0] * 10, errors={0, 1, 2})
    assert monitor2.check_slos("v1", p95_latency_ms=100) == []


def test_time_window_filters_old_observations():
    monitor = ModelMonitor()
    monitor.record("v1", 10.0, timestamp=1000.0)
    monitor.record("v1", 900.0, timestamp=2000.0)
    assert monitor.latency_stats("v1", since=1500.0)["count"] == 1
    assert monitor.latency_stats("v1", since=1500.0)["p95_ms"] == 900.0
    assert monitor.latency_stats("v1", since=3000.0)["count"] == 0


def test_summary_combines_stats_and_alert_count():
    monitor = ModelMonitor()
    _fill(monitor, "v1", [10.0] * 10, errors={0})
    monitor.check_slos("v1", max_error_rate=0.05)  # 0.1 error rate -> breach
    summary = monitor.summary("v1")
    assert summary["model_version"] == "v1"
    assert summary["count"] == 10
    assert summary["error_rate"] == 0.1
    assert summary["alerts"] == 1
    assert summary["p50_ms"] == 10.0
