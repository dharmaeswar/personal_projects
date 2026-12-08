import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dataflow import monitoring  # noqa: E402


def test_metrics_snapshot_and_thresholds_quiet():
    metrics = monitoring.Metrics()
    metrics.inc("loaded", 24)
    assert metrics.snapshot() == {"loaded": 24}
    assert metrics.check_thresholds(lag=0) == []


def test_error_threshold_alert():
    metrics = monitoring.Metrics()
    metrics.inc("errors", 5)
    alerts = metrics.check_thresholds(lag=0)
    assert len(alerts) == 1
    assert "5 errors" in alerts[0]


def test_lag_threshold_alert():
    metrics = monitoring.Metrics()
    alerts = metrics.check_thresholds(lag=50)
    assert len(alerts) == 1
    assert "lag 50" in alerts[0]


def test_scan_logs_counts_levels():
    lines = ["INFO started", "INFO loaded 24 rows", "ERROR bad row",
             "WARN slow consumer", "ERROR timeout"]
    counts, error_lines = monitoring.scan_logs(lines)
    assert counts == {"INFO": 2, "ERROR": 2, "WARN": 1}
    assert len(error_lines) == 2


def test_error_spike_detection():
    assert monitoring.detect_error_spike({"ERROR": 5}) is True
    assert monitoring.detect_error_spike({"ERROR": 4}) is False
    assert monitoring.detect_error_spike({}) is False
