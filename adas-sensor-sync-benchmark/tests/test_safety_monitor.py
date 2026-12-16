import pytest

from sensor_sync.safety_monitor import (
    release_gate,
    score_runtime_monitor,
    slice_residuals,
    wilson_upper,
)


def _records(sensor, condition, residuals):
    return [
        {"sensor": sensor, "condition": condition, "residual_ms": r}
        for r in residuals
    ]


def test_wilson_upper_small_clean_slice_is_not_proven_safe():
    # 0 failures in 10 trials still allows a sizeable true rate.
    assert wilson_upper(0, 10) > 0.2
    # Same clean record over many trials tightens the bound.
    assert wilson_upper(0, 1000) < 0.01
    assert wilson_upper(0, 0) == 1.0
    with pytest.raises(ValueError):
        wilson_upper(3, 2)


def test_slice_residuals_finds_ood_slice_hidden_by_aggregate():
    records = _records("camera", "day", [0.5] * 200)
    records += _records("camera", "rain_night", [8.0] * 20 + [1.0] * 80)
    slices = {s.condition: s for s in slice_residuals(records, 5.0)}
    assert slices["day"].failures == 0
    assert slices["rain_night"].failure_rate == pytest.approx(0.2)
    assert slices["rain_night"].wilson_upper_95 > 0.2
    assert slices["rain_night"].max_abs_ms == 8.0


def test_runtime_monitor_detection_and_false_alarm_rates():
    records = (
        [{"residual_ms": 9.0, "is_fault": True}] * 8
        + [{"residual_ms": 1.0, "is_fault": True}] * 2
        + [{"residual_ms": 7.0, "is_fault": False}] * 5
        + [{"residual_ms": 0.5, "is_fault": False}] * 95
    )
    score = score_runtime_monitor(records, alert_ms=5.0)
    assert score.detection_rate == pytest.approx(0.8)
    assert score.false_alarm_rate == pytest.approx(0.05)
    assert score.alerts == 13


def test_release_gate_blocks_unbounded_slice_with_reason():
    candidate = slice_residuals(_records("lidar", "fog", [9.0] * 10 + [0.5] * 90))
    verdict = release_gate(candidate, max_wilson_upper=0.05)
    assert verdict["passed"] is False
    assert "lidar/fog" in verdict["reasons"][0]


def test_release_gate_blocks_regression_vs_baseline():
    baseline = slice_residuals(_records("radar", "day", [0.5] * 1000))
    candidate = slice_residuals(
        _records("radar", "day", [9.0] * 30 + [0.5] * 970)
    )
    verdict = release_gate(
        candidate, baseline, max_wilson_upper=0.10, max_regression=0.01
    )
    assert verdict["passed"] is False
    assert any("regressed" in r for r in verdict["reasons"])


def test_release_gate_passes_clean_large_slices():
    candidate = slice_residuals(_records("imu", "day", [0.5] * 1000))
    verdict = release_gate(candidate, max_wilson_upper=0.05)
    assert verdict == {"passed": True, "reasons": []}
