from mlops.monitoring import Monitor


def _filled(version="v1", n=100, errors=5):
    monitor = Monitor()
    for i in range(n):
        monitor.record(version, latency_ms=10.0 + i * 0.1, ok=i >= errors)
    return monitor


def test_stats_percentiles_and_error_rate():
    monitor = _filled()
    stats = monitor.stats("v1")
    assert stats["n"] == 100
    assert stats["p50_ms"] == 15.0
    assert stats["error_rate"] == 0.05


def test_slo_passes_within_limits():
    monitor = _filled()
    result = monitor.check_slo("v1", p95_limit_ms=25.0, max_error_rate=0.10)
    assert result["slo_ok"] is True


def test_slo_breach_records_alert():
    monitor = _filled()
    result = monitor.check_slo("v1", p95_limit_ms=15.0, max_error_rate=0.01)
    assert result["slo_ok"] is False
    assert len(result["breaches"]) == 2
    assert len(monitor.alerts) == 2


def test_window_bounds_history():
    monitor = Monitor(window=10)
    for i in range(30):
        monitor.record("v1", latency_ms=1.0, ok=True)
    assert monitor.stats("v1")["n"] == 10


def test_prometheus_export():
    monitor = _filled()
    text = monitor.prometheus()
    assert 'mlops_p95_latency_ms{version="v1"}' in text
    assert 'mlops_error_rate{version="v1"} 0.05' in text
    assert 'mlops_requests_total{version="v1"} 100' in text
