"""Tests for the end-to-end pipeline."""

from linux_sensor.pipeline import run_pipeline


def test_pipeline_processes_all_events_no_drops():
    report = run_pipeline(event_count=500, seed=7, ring_capacity=256, workers=2)
    # 500 requested + 14 planted-pattern events = 514 generated.
    assert report.events_generated == 514
    assert report.events_processed == report.events_generated
    assert report.events_dropped == 0
    assert report.telemetry_lost == 0
    assert report.telemetry_records == report.events_processed + len(report.findings)


def test_pipeline_finds_planted_patterns():
    report = run_pipeline(event_count=500, seed=7, ring_capacity=256, workers=2)
    rules = {f.rule for f in report.findings}
    assert "unsigned_exec_outbound" in rules
    assert "file_access_burst" in rules


def test_small_ring_drops_are_counted():
    # pace 0: the producer floods the ring in a burst, so a capacity-1
    # ring must drop. Drops are counted, not hidden.
    report = run_pipeline(event_count=500, seed=7, ring_capacity=1, workers=1, pace_s=0)
    assert report.events_dropped > 0
    assert report.events_processed + report.events_dropped == report.events_generated


def test_sink_failures_are_retried_not_lost():
    report = run_pipeline(event_count=200, seed=7, ring_capacity=256,
                          workers=2, sink_fail_times=2)
    assert report.telemetry_lost == 0
    assert report.failed_flushes == 2
