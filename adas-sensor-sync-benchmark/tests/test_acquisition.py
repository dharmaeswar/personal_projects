"""Tests for sensor acquisition: rates, offsets, drift, drops."""

import pytest

from sensor_sync.acquisition import DEFAULT_SENSORS, SensorConfig, acquire, acquire_all


def test_frame_count_matches_rate():
    stream = acquire(SensorConfig("imu", rate_hz=200.0), duration_s=5.0, seed=1)
    assert stream.expected_frames == 1000
    assert len(stream.frames) == 1000


def test_sensor_timestamp_carries_offset():
    stream = acquire(
        SensorConfig("camera", rate_hz=30.0, offset_ms=12.0, drift_ppm=0.0, jitter_ms=0.0),
        duration_s=1.0,
        seed=1,
    )
    for frame in stream.frames:
        assert frame.sensor_ts - frame.true_ts == pytest.approx(0.012, abs=1e-9)


def test_drift_grows_with_time():
    stream = acquire(
        SensorConfig("gps", rate_hz=10.0, offset_ms=0.0, drift_ppm=1000.0, jitter_ms=0.0),
        duration_s=10.0,
        seed=1,
    )
    first = stream.frames[0]
    last = stream.frames[-1]
    assert (first.sensor_ts - first.true_ts) == pytest.approx(0.0, abs=1e-9)
    # 1000 ppm over 9.9 s -> ~9.9 ms of drift on the last frame.
    assert (last.sensor_ts - last.true_ts) == pytest.approx(0.0099, abs=1e-6)


def test_drops_are_counted_and_bounded():
    stream = acquire(
        SensorConfig("lidar", rate_hz=10.0, drop_rate=0.2), duration_s=10.0, seed=7
    )
    assert stream.expected_frames == 100
    assert 0 < stream.dropped < 100
    assert stream.dropped == 100 - len(stream.frames)
    assert 0.05 < stream.drop_rate_observed < 0.35


def test_invalid_inputs_rejected():
    with pytest.raises(ValueError):
        acquire(SensorConfig("imu", rate_hz=100.0), duration_s=0.0)
    with pytest.raises(ValueError):
        acquire(SensorConfig("imu", rate_hz=100.0, drop_rate=1.0), duration_s=1.0)


def test_acquire_all_covers_default_sensors():
    streams = acquire_all(DEFAULT_SENSORS, duration_s=2.0)
    assert set(streams) == {"imu", "gps", "camera", "radar", "lidar"}
    assert 395 <= len(streams["imu"].frames) <= 400
    assert len(streams["gps"].frames) == 20


def test_acquisition_is_deterministic_for_a_seed():
    a = acquire(SensorConfig("radar", rate_hz=20.0, offset_ms=5.0, jitter_ms=1.0, drop_rate=0.05), duration_s=3.0, seed=3)
    b = acquire(SensorConfig("radar", rate_hz=20.0, offset_ms=5.0, jitter_ms=1.0, drop_rate=0.05), duration_s=3.0, seed=3)
    assert [(f.sensor_ts, f.value) for f in a.frames] == [(f.sensor_ts, f.value) for f in b.frames]
