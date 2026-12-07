"""Tests for the signal backtesting engine."""

import pytest

from etf_analytics.backtest import (
    BacktestCosts,
    position_cap,
    run_backtest,
    stress_costs,
    trade_cost_bps,
)

SIGNALS = [1, 1, 0, -1, -1]
RETURNS = [0.01, 0.02, 0.01, -0.01, 0.02]


def test_trade_cost_sums_components():
    assert trade_cost_bps(BacktestCosts()) == 4.5
    assert trade_cost_bps(BacktestCosts(1.0, 1.0, 1.0, 0.0)) == 3.0


def test_position_cap_liquidity_limit():
    # 10% of $5m ADV = $500k, below the $1m wanted notional
    assert position_cap(1_000_000.0, 5_000_000.0) == 500_000.0
    # Small ADV still binds; a small wanted notional passes through
    assert position_cap(100_000.0, 5_000_000.0) == 100_000.0
    with pytest.raises(ValueError):
        position_cap(100_000.0, 0.0)


def test_backtest_net_returns_hand_computed():
    # One-way cost 4.5bps = 0.00045; funding 0.5bps/day = 0.00005.
    # Day1: 1*0.01 - 0.00005 - 0.00045 = 0.0095 (trade, 0 -> 1)
    # Day2: 1*0.02 - 0.00005 = 0.01995 (hold)
    # Day3: 0 - 0.00045 = -0.00045 (trade, 1 -> 0)
    # Day4: -1*-0.01 - 0.00005 - 0.00045 = 0.0095 (trade, 0 -> -1)
    # Day5: -1*0.02 - 0.00005 = -0.02005 (hold)
    result = run_backtest(SIGNALS, RETURNS)
    assert result["net_returns"] == [0.0095, 0.01995, -0.00045, 0.0095, -0.02005]
    assert result["trades"] == 3
    assert result["days"] == 5


def test_backtest_summary_fields():
    result = run_backtest(SIGNALS, RETURNS)
    assert result["final_equity"] > 1_000_000.0
    assert result["total_return_pct"] > 0
    assert 0.0 <= result["max_drawdown_pct"] <= 100.0
    assert 0.0 <= result["hit_rate_pct"] <= 100.0
    assert isinstance(result["sharpe_ratio"], float)


def test_backtest_flat_signals_pay_no_funding():
    result = run_backtest([0, 0, 0, 0, 0], RETURNS)
    assert result["net_returns"] == [0.0, 0.0, 0.0, 0.0, 0.0]
    assert result["trades"] == 0
    assert result["total_return_pct"] == 0.0


def test_backtest_rejects_bad_inputs():
    with pytest.raises(ValueError):
        run_backtest([1, 1], RETURNS)
    with pytest.raises(ValueError):
        run_backtest([1, 1, 1, 1], RETURNS)
    with pytest.raises(ValueError):
        run_backtest([2, 1, 0, -1, -1], RETURNS)


def test_stress_costs_worsen_returns():
    stressed = stress_costs(SIGNALS, RETURNS, {"1x": 1.0, "2x": 2.0, "4x": 4.0})
    assert stressed["1x"] > stressed["2x"] > stressed["4x"]
