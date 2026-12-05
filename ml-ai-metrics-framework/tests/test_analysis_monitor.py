"""Tests for time-series analysis (pandas) and the monitor."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from mlmetrics.analysis import compare_windows, describe, rolling_stats  # noqa: E402
from mlmetrics.monitor import Monitor, Threshold  # noqa: E402
from mlmetrics.plot import line_chart_svg  # noqa: E402


def test_describe_percentiles():
    stats = describe([(float(t), float(t)) for t in range(1, 101)])
    assert stats["count"] == 100
    assert stats["mean"] == 50.5
    assert stats["p50"] == 50.5
    assert stats["p95"] == 95.05
    assert stats["min"] == 1.0
    assert stats["max"] == 100.0


def test_describe_empty():
    assert describe([]) == {"count": 0}


def test_compare_windows_regression_and_noise():
    flat = [(float(t), 100.0) for t in range(100)]
    result = compare_windows(flat, 50.0)
    assert result["verdict"] == "no significant change"
    assert result["mean_change_pct"] == 0.0

    before = [(float(t), 100.0) for t in range(50)]
    after = [(float(t), 130.0) for t in range(50, 100)]
    result = compare_windows(before + after, 50.0)
    assert result["verdict"] == "regression"
    assert result["mean_change_pct"] == 30.0

    improved = [(float(t), 80.0) for t in range(50, 100)]
    result = compare_windows(before + improved, 50.0)
    assert result["verdict"] == "improvement"


def test_compare_windows_insufficient_data():
    result = compare_windows([(1.0, 100.0)], 2.0)
    assert result["verdict"] == "insufficient data"


def test_rolling_stats_window():
    series = [(float(t), 10.0) for t in range(0, 601, 60)]  # 1-min spacing
    rolled = rolling_stats(series, window="5min")
    assert list(rolled.columns) == ["rolling_mean", "rolling_std", "rolling_count"]
    assert (rolled["rolling_mean"] == 10.0).all()
    assert rolled["rolling_count"].max() == 5


def test_threshold_warn_critical_ok():
    t = Threshold("latency_ms", warn=120.0, critical=200.0)
    assert t.check(100.0) == "ok"
    assert t.check(150.0) == "warning"
    assert t.check(250.0) == "critical"
    t_low = Threshold("throughput", warn=50.0, critical=20.0, higher_is_worse=False)
    assert t_low.check(60.0) == "ok"
    assert t_low.check(30.0) == "warning"
    assert t_low.check(10.0) == "critical"


def test_monitor_check_snapshot():
    monitor = Monitor([Threshold("latency_ms", warn=120.0, critical=200.0)])
    snapshot = {"histograms": {"latency_ms": {"p95": 150.0}},
                "counters": {}, "gauges": {}}
    assert monitor.check_snapshot(snapshot) == {"latency_ms": (150.0, "warning")}


def test_monitor_regression_needs_samples():
    base = [(float(t), 100.0) for t in range(10)]
    cur = [(float(t), 200.0) for t in range(10)]
    result = Monitor.check_regression(base, cur)
    assert result["verdict"] == "inconclusive: too few samples"


def test_monitor_regression_verdicts():
    base = [(float(t), 100.0) for t in range(40)]
    worse = [(float(t), 120.0) for t in range(40)]
    assert Monitor.check_regression(base, worse)["verdict"] == "regression"
    better = [(float(t), 85.0) for t in range(40)]
    assert Monitor.check_regression(base, better)["verdict"] == "improvement"
    same = [(float(t), 102.0) for t in range(40)]
    assert Monitor.check_regression(base, same)["verdict"] == "no significant change"


def test_plot_svg_contains_series_and_threshold():
    series = [(0.0, 10.0), (1.0, 20.0), (2.0, 15.0)]
    svg = line_chart_svg(series, "latency", threshold=18.0)
    assert "<svg" in svg and "<polyline" in svg
    assert "threshold 18" in svg
    assert line_chart_svg([], "empty") .count("No data") == 1
