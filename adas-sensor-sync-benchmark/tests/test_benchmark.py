"""Tests for the system-level benchmark."""

import pytest

from sensor_sync.acquisition import DEFAULT_SENSORS
from sensor_sync.benchmark import benchmark, format_report


def test_benchmark_counts_frames():
    result = benchmark(duration_s=10.0)
    # 200 + 10 + 30 + 20 + 10 Hz over 10 s = 2700 expected frames.
    assert result.total_expected == 2700
    assert 2600 < result.total_frames <= 2700
    assert len(result.per_sensor) == 5


def test_benchmark_shows_sync_improvement():
    result = benchmark(duration_s=10.0)
    assert result.worst_sync_error_after_ms < result.worst_sync_error_before_ms
    assert result.sync_improvement_factor > 3.0
    assert result.worst_sync_error_after_ms < 5.0


def test_benchmark_drop_rate_is_small():
    result = benchmark(duration_s=10.0)
    assert result.overall_drop_rate_pct < 1.0
    for sensor in result.per_sensor:
        # Per-sensor drop is a small-sample rate (e.g. 1 of 100 GPS/LiDAR
        # frames = 1.00%); the bound is on the observed rate, not the config.
        assert sensor.drop_rate_pct < 2.0
        assert sensor.aligned_coverage_pct > 90.0


def test_benchmark_throughput_matches_rates():
    result = benchmark(duration_s=10.0)
    by_name = {s.sensor: s for s in result.per_sensor}
    assert by_name["imu"].throughput_fps == pytest.approx(200.0, abs=1.0)
    assert by_name["gps"].throughput_fps == pytest.approx(10.0, abs=0.5)
    assert by_name["camera"].throughput_fps == pytest.approx(30.0, abs=1.0)


def test_report_is_plain_text_and_complete():
    result = benchmark(duration_s=2.0)
    report = format_report(result)
    for name in ("imu", "gps", "camera", "radar", "lidar"):
        assert name in report
    assert "Worst sensor sync error" in report
    assert "frames/s processed" in report
