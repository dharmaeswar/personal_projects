"""Tests for P50/P95 measurement and the concurrent load harness."""
from query_platform import FieldDef, QueryPlatformService
from query_platform.perf import LatencyRecorder, LoadHarness, percentile


def test_percentile_nearest_rank():
    assert percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 50) == 5
    assert percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 95) == 10
    assert percentile([], 95) is None
    assert percentile([7], 50) == 7


def test_recorder_summary_reports_p50_p95_max():
    rec = LatencyRecorder()
    for ms in [1, 2, 3, 4, 5, 6, 7, 8, 9, 100]:
        rec.record("query", ms)
    summary = rec.summary()["query"]
    assert summary["count"] == 10
    assert summary["p50_ms"] == 5
    assert summary["p95_ms"] == 100
    assert summary["max_ms"] == 100


def test_load_harness_runs_mixed_load_and_reports_tail_latency():
    svc = QueryPlatformService()
    svc.define_schema("acme", "rows", [
        FieldDef("title", "string", required=True),
        FieldDef("status", "string", required=True),
        FieldDef("amount", "number", required=True),
    ])
    harness = LoadHarness(svc)
    report = harness.run("acme", "rows", workers=2, ops_per_worker=12)
    assert report["operations"] == 24
    assert report["errors"] == 0
    assert report["latency"]["query"]["count"] == 8  # every 3rd op is a query
    assert report["latency"]["write"]["count"] == 16
    assert report["latency"]["query"]["p95_ms"] is not None
    assert report["latency"]["write"]["p95_ms"] is not None
    assert svc.store.count("acme", "rows") == 16
