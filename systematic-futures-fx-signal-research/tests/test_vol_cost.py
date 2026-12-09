"""Tests for volatility, dispersion and transaction-cost research."""

import numpy as np
import pandas as pd
import pytest

from sys_signal_research.data import daily_returns, generate_prices
from sys_signal_research.vol_cost import (
    cross_sectional_dispersion,
    dispersion_pnl,
    dispersion_signal,
    estimate_trade_costs,
    ewma_volatility,
    transaction_cost_bps,
    vol_cost_report,
    vol_forecast_accuracy,
)


@pytest.fixture(scope="module")
def prices():
    return generate_prices(seed=42)


@pytest.fixture(scope="module")
def rets(prices):
    return daily_returns(prices)


def test_ewma_volatility_is_annualised_and_bounded(rets):
    vol = ewma_volatility(rets["ES"])
    clean = vol.dropna()
    assert len(clean) > 1000
    # Seeded ES vol is 16% annualised; EWMA should track near it.
    assert 0.05 < clean.mean() < 0.35
    assert (clean > 0).all()


def test_ewma_volatility_has_no_lookahead():
    rng = np.random.default_rng(7)
    series = pd.Series(rng.normal(0, 0.01, 100))
    vol = ewma_volatility(series)
    # Changing the last return must not change earlier forecasts.
    changed = series.copy()
    changed.iloc[-1] = 0.5
    vol_changed = ewma_volatility(changed)
    pd.testing.assert_series_equal(vol.iloc[:-1], vol_changed.iloc[:-1])


def test_vol_forecast_accuracy_reports_sane_numbers(rets):
    acc = vol_forecast_accuracy(rets["ES"])
    assert acc["n_days"] > 1000
    assert 0.05 < acc["mean_forecast"] < 0.35
    assert 0.05 < acc["mean_realised"] < 0.35
    assert abs(acc["bias"]) < 0.10
    assert acc["rmse"] > 0
    assert acc["correlation"] > 0.3


def test_dispersion_is_positive_and_varies(rets):
    disp = cross_sectional_dispersion(rets)
    assert (disp > 0).all()
    assert disp.std() > 0
    assert len(disp) == len(rets)


def test_dispersion_signal_is_bounded_and_lagged(rets):
    disp = cross_sectional_dispersion(rets)
    sig = dispersion_signal(disp)
    assert ((sig >= -1.0) & (sig <= 1.0)).all()
    # First lookback-1 days have no full history: signal is zero there.
    assert (sig.iloc[:62] == 0.0).all()
    assert (sig.iloc[62:] != 0.0).any()


def test_dispersion_pnl_applies_positions_next_day(rets):
    disp = cross_sectional_dispersion(rets)
    sig = dispersion_signal(disp)
    pnl = dispersion_pnl(disp, sig)
    # Position on day t is the signal from day t-1.
    assert pnl["position"].iloc[10] == sig.iloc[9]
    assert pnl["pnl"].iloc[10] == pytest.approx(
        sig.iloc[9] * (disp.iloc[10] - disp.iloc[9])
    )


def test_transaction_cost_spread_only_at_zero_size():
    # A vanishingly small trade pays only the half-spread.
    assert transaction_cost_bps(1.0, 100_000_000, 2.0) == pytest.approx(1.0, abs=0.01)


def test_transaction_cost_grows_with_participation():
    small = transaction_cost_bps(100_000, 100_000_000, 2.0)
    large = transaction_cost_bps(10_000_000, 100_000_000, 2.0)
    assert large > small
    # 1% participation: impact = 10 * sqrt(0.01) = 1bp, plus 1bp half-spread.
    assert transaction_cost_bps(1_000_000, 100_000_000, 2.0) == pytest.approx(2.0)


def test_transaction_cost_rejects_bad_inputs():
    with pytest.raises(ValueError):
        transaction_cost_bps(0, 100_000_000, 2.0)
    with pytest.raises(ValueError):
        transaction_cost_bps(1_000_000, 0, 2.0)
    with pytest.raises(ValueError):
        transaction_cost_bps(1_000_000, 100_000_000, -1.0)


def test_estimate_trade_costs_totals(rets):
    trades = pd.Series([1_000_000, 2_000_000, 500_000])
    costs = estimate_trade_costs(trades, 100_000_000, 2.0)
    assert (costs["cost_bps"] > 0).all()
    assert (costs["cost_value"] > 0).all()
    assert costs["cost_value"].iloc[1] > costs["cost_value"].iloc[0]
    assert costs["cost_value"].sum() == pytest.approx(
        (trades * costs["cost_bps"] / 10_000.0).sum()
    )


def test_vol_cost_report_runs(prices):
    report = vol_cost_report(prices)
    assert set(report["vol_forecast_accuracy"]) == set(prices.columns)
    assert report["mean_dispersion"] > 0
    assert 0.0 <= report["dispersion_signal_hit_rate"] <= 1.0
    assert report["sample_trade_cost_bps"] == pytest.approx(2.0)
