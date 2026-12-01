"""Tests for telemetry batching."""

from linux_sensor.telemetry import ListSink, TelemetryBatcher


def test_flushes_on_batch_size():
    sink = ListSink()
    batcher = TelemetryBatcher(sink, batch_size=3)
    batcher.add({"a": 1})
    batcher.add({"a": 2})
    assert len(sink.received) == 0
    batcher.add({"a": 3})
    assert len(sink.received) == 3
    assert batcher.stats.flushed_batches == 1


def test_close_flushes_remainder():
    sink = ListSink()
    batcher = TelemetryBatcher(sink, batch_size=100)
    batcher.add({"a": 1})
    batcher.close()
    assert len(sink.received) == 1


def test_retry_recovers_after_failures():
    sink = ListSink(fail_times=2)
    batcher = TelemetryBatcher(sink, batch_size=10, max_retries=3)
    batcher.add({"a": 1})
    batcher.close()
    assert len(sink.received) == 1
    assert batcher.stats.failed_flushes == 2
    assert batcher.stats.lost_records == 0


def test_records_lost_after_retries_exhausted():
    sink = ListSink(fail_times=99)
    batcher = TelemetryBatcher(sink, batch_size=10, max_retries=2)
    batcher.add({"a": 1})
    batcher.add({"a": 2})
    batcher.close()
    assert len(sink.received) == 0
    assert batcher.stats.lost_records == 2
    assert batcher.stats.failed_flushes == 3  # 1 initial + 2 retries


def test_empty_flush_is_noop():
    sink = ListSink()
    batcher = TelemetryBatcher(sink, batch_size=5)
    batcher.flush()
    assert batcher.stats.flushed_batches == 0
    assert sink.attempts == 0
