"""Tests for offset estimation, correction and reference alignment."""

import pytest

from sensor_sync.acquisition import DEFAULT_SENSORS, SensorConfig, acquire, acquire_all
from sensor_sync.sync import align_to_reference, correct_frame, estimate_offsets, sync_error_ms


def _streams():
    return acquire_all(DEFAULT_SENSORS, duration_s=10.0)


def test_offset_estimate_recovers_true_offset():
    streams = _streams()
    results = estimate_offsets(streams, duration_s=10.0)
    for name, stream in streams.items():
        # Median over 100 pulses with ~1 ms jitter: estimate within 1.5 ms.
        assert abs(results[name].offset_ms - stream.config.offset_ms) < 1.5, name


def test_drift_estimate_recovers_true_drift():
    streams = _streams()
    results = estimate_offsets(streams, duration_s=10.0)
    for name, stream in streams.items():
        # Slope from 100 pulses is still jitter-limited; 150 ppm is the
        # bound the estimator honestly guarantees at these jitter levels.
        assert abs(results[name].drift_ppm - stream.config.drift_ppm) < 150.0, name


def test_correction_cuts_sync_error():
    streams = _streams()
    results = estimate_offsets(streams, duration_s=10.0)
    for name, stream in streams.items():
        before = sync_error_ms(stream)
        after = sync_error_ms(stream, results[name])
        assert after["mean_abs_ms"] < before["mean_abs_ms"]
        assert after["mean_abs_ms"] < 2.0, name  # sub-2 ms mean error after correction
        assert after["max_abs_ms"] < before["max_abs_ms"]


def test_zero_offset_sensor_needs_no_correction():
    stream = acquire(
        SensorConfig("gps", rate_hz=10.0, offset_ms=0.0, drift_ppm=0.0, jitter_ms=0.0),
        duration_s=5.0,
        seed=1,
    )
    err = sync_error_ms(stream)
    assert err["mean_abs_ms"] == pytest.approx(0.0, abs=1e-9)


def test_alignment_covers_the_grid_and_tracks_the_signal():
    streams = _streams()
    results = estimate_offsets(streams, duration_s=10.0)
    grid = [i / 30.0 for i in range(300)]
    aligned = align_to_reference(streams["camera"], results["camera"], grid)
    assert len(aligned) == 300
    covered = [v for _, v in aligned if v is not None]
    assert len(covered) / len(grid) > 0.95
    # Camera signal is sin(pi * t): at t=0.5 the value should be near +1.
    near_half = [v for t, v in aligned if v is not None and abs(t - 0.5) < 0.02]
    assert near_half and sum(near_half) / len(near_half) == pytest.approx(1.0, abs=0.15)


def test_alignment_returns_none_outside_coverage():
    streams = _streams()
    results = estimate_offsets(streams, duration_s=10.0)
    aligned = align_to_reference(streams["gps"], results["gps"], [-1.0, 0.0, 5.0, 20.0])
    assert aligned[0][1] is None
    assert aligned[3][1] is None
    assert aligned[1][1] is not None
    assert aligned[2][1] is not None


def test_correct_frame_moves_timestamp_onto_reference():
    stream = acquire(
        SensorConfig("imu", rate_hz=200.0, offset_ms=10.0, drift_ppm=0.0, jitter_ms=0.0),
        duration_s=1.0,
        seed=1,
    )
    results = estimate_offsets({"imu": stream}, duration_s=1.0)
    for frame in stream.frames:
        assert correct_frame(frame, results["imu"]) == pytest.approx(frame.true_ts, abs=1e-6)
