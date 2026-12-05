"""Tests for the SQLite time-series store."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from mlmetrics.store import MetricStore  # noqa: E402


def test_insert_and_series_ordering():
    with MetricStore() as store:
        store.insert_many([
            ("latency_ms", 30.0, 120.0, "v1.2", "svc", "h1"),
            ("latency_ms", 10.0, 100.0, "v1.2", "svc", "h1"),
            ("latency_ms", 20.0, 110.0, "v1.2", "svc", "h1"),
        ])
        assert store.count("latency_ms") == 3
        assert store.series("latency_ms") == [(10.0, 100.0), (20.0, 110.0), (30.0, 120.0)]


def test_series_filters_by_release_and_window():
    with MetricStore() as store:
        store.insert_many([
            ("latency_ms", 10.0, 100.0, "v1.1", "svc", "h1"),
            ("latency_ms", 20.0, 110.0, "v1.2", "svc", "h1"),
            ("latency_ms", 30.0, 120.0, "v1.2", "svc", "h1"),
        ])
        assert store.series("latency_ms", release="v1.1") == [(10.0, 100.0)]
        assert store.series("latency_ms", start=25.0) == [(30.0, 120.0)]
        assert store.series("latency_ms", end=20.0) == [(10.0, 100.0), (20.0, 110.0)]


def test_summary_and_listings():
    with MetricStore() as store:
        store.insert_many([
            ("latency_ms", 10.0, 100.0, "v1.1", "svc", "h1"),
            ("latency_ms", 20.0, 200.0, "v1.1", "svc", "h1"),
            ("throughput", 10.0, 50.0, "v1.1", "svc", "h1"),
        ])
        summary = store.summary("latency_ms")
        assert summary["count"] == 2
        assert summary["min"] == 100.0
        assert summary["max"] == 200.0
        assert summary["mean"] == 150.0
        assert store.metrics() == ["latency_ms", "throughput"]
        assert store.releases() == ["v1.1"]


def test_empty_series():
    with MetricStore() as store:
        assert store.series("missing_metric") == []
        assert store.count() == 0
