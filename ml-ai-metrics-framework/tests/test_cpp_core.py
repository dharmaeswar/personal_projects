"""Tests for the C++ metrics core, exercised through the Python bindings."""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
LIB = os.path.join(ROOT, "mlmetrics", "libmetrics.so")

if not os.path.exists(LIB):
    subprocess.run(["bash", os.path.join(ROOT, "scripts", "build_cpp.sh")],
                   check=True)

from mlmetrics.bindings import Metrics  # noqa: E402


def test_counter_accumulates():
    with Metrics() as m:
        m.counter_inc("requests_total")
        m.counter_inc("requests_total", 4)
        m.counter_inc("errors_total", 2)
        snap = m.snapshot()
    assert snap["counters"]["requests_total"] == 5.0
    assert snap["counters"]["errors_total"] == 2.0


def test_gauge_latest_value_wins():
    with Metrics() as m:
        m.gauge_set("gpu_util_pct", 41.5)
        m.gauge_set("gpu_util_pct", 63.0)
        snap = m.snapshot()
    assert snap["gauges"]["gpu_util_pct"] == 63.0


def test_histogram_exact_percentiles():
    with Metrics() as m:
        for v in range(1, 101):  # 1..100 ms
            m.histogram_observe("latency_ms", float(v))
        snap = m.snapshot()
    hist = snap["histograms"]["latency_ms"]
    assert hist["count"] == 100
    assert hist["sum"] == 5050.0
    assert hist["min"] == 1.0
    assert hist["max"] == 100.0
    assert hist["mean"] == 50.5
    assert hist["p50"] == 50.0
    assert hist["p90"] == 90.0
    assert hist["p95"] == 95.0
    assert hist["p99"] == 99.0


def test_histogram_single_sample():
    with Metrics() as m:
        m.histogram_observe("latency_ms", 42.0)
        snap = m.snapshot()
    hist = snap["histograms"]["latency_ms"]
    assert hist["count"] == 1
    assert hist["p50"] == hist["p95"] == hist["p99"] == 42.0


def test_timer_records_elapsed_ms():
    with Metrics() as m:
        handle = m.timer_start()
        assert handle != 0
        m.timer_stop(handle, "work_ms")
        snap = m.snapshot()
    hist = snap["histograms"]["work_ms"]
    assert hist["count"] == 1
    assert 0.0 <= hist["max"] < 60_000.0  # elapsed, not a wall-clock jump


def test_timer_stop_unknown_handle_is_noop():
    with Metrics() as m:
        m.timer_stop(999_999, "work_ms")  # never started: must not crash
        snap = m.snapshot()
    assert "work_ms" not in snap["histograms"]


def test_empty_registry_snapshot():
    with Metrics() as m:
        snap = m.snapshot()
    assert snap == {"counters": {}, "gauges": {}, "histograms": {}}
