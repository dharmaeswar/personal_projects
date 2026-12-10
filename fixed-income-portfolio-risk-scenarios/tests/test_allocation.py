"""Tests for the allocation backtest / risk-forecast monitor (NYLIM 95486)."""
import math

import pytest

from fi_risk.allocation import (
    ASSETS, allocation_summary, backtest_allocation, covariance,
    inverse_vol_weights, monitor_allocation, portfolio_vol, seeded_returns,
    tactical_tilt, validate_risk_forecast,
)


def test_seeded_returns_deterministic_and_shaped():
    a, b = seeded_returns(60), seeded_returns(60)
    assert a == b
    assert set(a) == set(ASSETS)
    assert all(len(v) == 60 for v in a.values())


def test_seeded_returns_rejects_short_window():
    with pytest.raises(ValueError):
        seeded_returns(12)


def test_covariance_shrinkage_scales_off_diagonal_only():
    r = seeded_returns(60)
    raw, shrunk = covariance(r, shrinkage=0.0), covariance(r, shrinkage=0.5)
    assert raw[("equities", "equities")] == shrunk[("equities", "equities")]
    assert shrunk[("equities", "credit")] == pytest.approx(
        0.5 * raw[("equities", "credit")])


def test_inverse_vol_weights_long_only_capped_sum_one():
    w = inverse_vol_weights(seeded_returns(60), cap=0.60)
    assert sum(w.values()) == pytest.approx(1.0)
    assert all(0.0 <= v <= 0.60 + 1e-9 for v in w.values())
    # Cash is by far the lowest-vol asset, so it takes the cap.
    assert w["cash"] == pytest.approx(0.60, abs=1e-6)


def test_tactical_tilt_bounded_and_fully_invested():
    w = {a: 0.25 for a in ASSETS}
    out = tactical_tilt(w, {"equities": 0.10, "cash": -0.02}, strength=0.05)
    assert out["equities"] == pytest.approx(0.30)
    assert out["cash"] == pytest.approx(0.20)
    assert sum(out.values()) == pytest.approx(1.0)
    assert all(v >= 0 for v in out.values())


def test_backtest_no_lookahead_shape():
    bt = backtest_allocation(seeded_returns(120), train=36, step=12)
    assert len(bt["monthly_returns"]) == 84
    assert len(bt["rebalances"]) == 7
    assert all(sum(r["weights"].values()) == pytest.approx(1.0)
               for r in bt["rebalances"])
    assert all(v > 0 for v in bt["forecast_vols"])


def test_backtest_rejects_oversized_window():
    with pytest.raises(ValueError):
        backtest_allocation(seeded_returns(48), train=36, step=24)


def test_portfolio_vol_matches_single_asset():
    r = seeded_returns(60)
    cov = covariance(r, shrinkage=0.0)
    w = {a: 0.0 for a in ASSETS}
    w["equities"] = 1.0
    assert portfolio_vol(w, cov) == pytest.approx(
        math.sqrt(cov[("equities", "equities")]))


def test_validate_risk_forecast_reports_ratio():
    bt = backtest_allocation(seeded_returns(120))
    v = validate_risk_forecast(bt)
    assert v["blocks"] == 7
    assert v["min_ratio"] <= v["mean_forecast_realized_ratio"] <= v["max_ratio"]
    assert isinstance(v["biased"], bool)


def test_monitor_allocation_flags_drift():
    target = {a: 0.25 for a in ASSETS}
    drifted = dict(target, equities=0.40, cash=0.10)
    flags = monitor_allocation(drifted, target, tolerance=0.05)
    assert flags["equities"]["status"] == "BREACH"
    assert flags["credit"]["status"] == "OK"


def test_allocation_summary_end_to_end():
    s = allocation_summary()
    assert s["rebalances"] == 7
    assert s["backtest_months"] == 84
    assert s["realized_vol"] > 0
    assert set(s["drift_flags"]) == set(ASSETS)
