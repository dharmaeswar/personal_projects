"""Tests for eval_platform.dynamics — time-series evaluation."""

import math

import pytest

from eval_platform.dynamics import (
    derivative,
    detect_anomalies,
    drift_check,
    segment_by_level,
    smooth,
    subsystem_summary,
)


def test_derivative_linear_series_is_constant_slope():
    assert derivative([0.0, 1.0, 2.0, 3.0], 0.5) == [2.0, 2.0, 2.0, 2.0]


def test_derivative_quadratic_matches_analytic_slope():
    # f(t) = t^2 sampled at dt=0.1; central differences are exact for quadratics.
    values = [t * t for t in (0.0, 0.1, 0.2, 0.3)]
    got = derivative(values, 0.1)
    assert got[1] == pytest.approx(0.2)
    assert got[2] == pytest.approx(0.4)


def test_derivative_edge_cases():
    assert derivative([], 0.1) == []
    assert derivative([5.0], 0.1) == [0.0]
    with pytest.raises(ValueError):
        derivative([1.0, 2.0], 0.0)


def test_smooth_trailing_average():
    assert smooth([1.0, 2.0, 3.0, 4.0], 2) == [1.0, 1.5, 2.5, 3.5]
    assert smooth([2.0, 4.0], 5) == [2.0, 3.0]
    with pytest.raises(ValueError):
        smooth([1.0], 0)


def test_detect_anomalies_flags_spike_not_steady_series():
    steady = [10.0, 10.1, 9.9, 10.0, 10.1, 9.9, 10.0]
    assert detect_anomalies(steady, 3) == []
    spiked = steady + [25.0]
    assert detect_anomalies(spiked, 3) == [7]


def test_detect_anomalies_flat_history_flags_any_change():
    assert detect_anomalies([5.0, 5.0, 5.0, 5.0, 6.0], 4) == [4]
    assert detect_anomalies([5.0, 5.0, 5.0, 5.0, 5.0], 4) == []


def test_detect_anomalies_needs_window_two():
    with pytest.raises(ValueError):
        detect_anomalies([1.0, 2.0, 3.0], 1)


def test_segment_by_level_groups_contiguous_runs():
    values = [0.1, 0.2, 0.5, 0.6, 0.9, 0.4]
    segs = segment_by_level(values, 0.3, 0.8)
    assert [(s["label"], s["start"], s["end"]) for s in segs] == [
        ("low", 0, 2),
        ("normal", 2, 4),
        ("high", 4, 5),
        ("normal", 5, 6),
    ]
    assert segs[0]["mean"] == pytest.approx(0.15)
    assert segs[1]["mean"] == pytest.approx(0.55)


def test_segment_by_level_empty_and_bad_bounds():
    assert segment_by_level([], 0.0, 1.0) == []
    with pytest.raises(ValueError):
        segment_by_level([0.5], 1.0, 1.0)


def test_subsystem_summary_stats():
    out = subsystem_summary({"perception": [1.0, 2.0, 3.0], "planning": []})
    assert out["perception"]["n"] == 3
    assert out["perception"]["mean"] == pytest.approx(2.0)
    assert out["perception"]["std"] == pytest.approx(math.sqrt(2 / 3))
    assert out["perception"]["min"] == 1.0
    assert out["perception"]["max"] == 3.0
    assert out["planning"] == {
        "n": 0,
        "mean": None,
        "std": None,
        "min": None,
        "max": None,
    }


def test_drift_check_stable_vs_drifted():
    base = [10.0, 11.0, 9.0, 10.0, 11.0, 9.0]
    same = [10.0, 10.0, 11.0, 9.0, 10.0, 11.0]
    assert drift_check(base, same)["drifted"] is False
    shifted = [13.0, 14.0, 12.0, 13.0, 14.0, 12.0]
    moved = drift_check(base, shifted)
    assert moved["drifted"] is True
    assert moved["mean_shift"] == pytest.approx(3.0)
    noisy = [5.0, 15.0, 5.0, 15.0, 5.0, 15.0]
    assert drift_check(base, noisy)["drifted"] is True


def test_drift_check_rejects_empty_input():
    with pytest.raises(ValueError):
        drift_check([], [1.0])
    with pytest.raises(ValueError):
        drift_check([1.0], [])
