"""Tests for wind_forecast.monitoring: weekly windows, exceptions, explanations."""

from __future__ import annotations

import numpy as np
import pandas as pd

from wind_forecast.monitoring import (
    explain_worst_hours,
    monitor,
    plain_language_summary,
    weekly_windows,
)


def _series(days=28, seed=7):
    rng = np.random.default_rng(seed)
    n = 24 * days
    ts = pd.date_range("2026-01-01", periods=n, freq="h")
    actual = 50 + 10 * np.sin(np.arange(n) / 24 * 2 * np.pi) + rng.normal(0, 3, n)
    forecast = actual + rng.normal(0, 2, n)
    reference = np.roll(actual, 24)
    reference[:24] = np.nan
    return actual, forecast, reference, ts


def test_weekly_windows_splits_chronologically():
    actual, forecast, reference, ts = _series()
    windows = weekly_windows(actual, forecast, reference, ts)
    assert len(windows) == 4
    assert windows[0]["window_start"] == "2026-01-01"
    assert windows[0]["hours"] == 168
    assert windows[3]["window_end"] == "2026-01-28"
    for w in windows:
        assert w["mae_mw"] > 0
        assert "skill_vs_persistence" in w


def test_monitor_fit_for_use_when_no_breach():
    actual, forecast, reference, ts = _series()
    report = monitor(actual, forecast, reference, ts)
    assert report["status"] == "FIT FOR USE"
    assert report["exceptions"] == []
    assert report["pooled"]["mae_mw"] < 8.0
    assert len(report["windows"]) == 4


def test_monitor_flags_mae_breach_as_exception():
    actual, forecast, reference, ts = _series()
    bad = forecast.copy()
    bad[24 * 7:24 * 14] += 20.0  # wreck week 2 only
    report = monitor(actual, bad, reference, ts)
    assert report["status"] == "REVIEW"
    assert len(report["exceptions"]) == 1
    assert report["exceptions"][0]["window_start"] == "2026-01-08"
    assert "MAE" in report["exceptions"][0]["issues"][0]
    assert "escalate" in report["exceptions"][0]["action"]


def test_monitor_flags_bias_breach():
    actual, forecast, reference, ts = _series()
    biased = forecast.copy()
    biased[24 * 14:24 * 21] += 5.0  # steady over-forecast in week 3
    report = monitor(actual, biased, reference, ts)
    flagged = [e for e in report["exceptions"] if e["window_start"] == "2026-01-15"]
    assert len(flagged) == 1
    assert any("bias" in issue for issue in flagged[0]["issues"])


def test_explain_worst_hours_names_conditions():
    actual, forecast, reference, ts = _series()
    frame = pd.DataFrame(
        {
            "timestamp": ts,
            "generation_mw": actual,
            "forecast_mw": forecast,
            "wind_speed_ms": np.abs(np.random.default_rng(1).normal(10, 3, len(ts))),
            "nwp_a_ms": np.abs(np.random.default_rng(2).normal(10, 3, len(ts))),
            "nwp_b_ms": np.abs(np.random.default_rng(3).normal(10, 3, len(ts))),
        }
    )
    worst = explain_worst_hours(frame, top_n=3)
    assert len(worst) == 3
    max_err = float((frame["forecast_mw"] - frame["generation_mw"]).abs().max())
    assert abs(worst[0]["error_mw"]) == round(max_err, 2)
    for h in worst:
        assert h["plain_language"].startswith("At ")
        assert h["nwp_provider_spread_ms"] is not None


def test_plain_language_summary_states_status():
    actual, forecast, reference, ts = _series()
    good = monitor(actual, forecast, reference, ts)
    assert "fit for use" in plain_language_summary(good)
    assert "No exceptions" in plain_language_summary(good)
    bad = forecast.copy()
    bad[24 * 7:24 * 14] += 20.0
    review = monitor(actual, bad, reference, ts)
    summary = plain_language_summary(review)
    assert "needs review" in summary
    assert "breached" in summary
