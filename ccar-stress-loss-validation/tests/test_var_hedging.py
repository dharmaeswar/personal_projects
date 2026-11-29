"""Tests for the VaR / hedging / cash-flow validation module."""

import numpy as np
import pytest

from ccar_validation.var_hedging import (
    backtest_var,
    black_scholes_call_delta,
    build_var_hedging_section,
    cashflow_validation,
    delta_hedge_effectiveness,
    expected_shortfall,
    generate_cashflow_pool,
    generate_market_returns,
    historical_var,
    kupiec_test,
    monte_carlo_var,
    parametric_var,
)


def test_var_ordering_by_confidence():
    returns = generate_market_returns()["equities"].to_numpy()
    var95 = historical_var(returns, 0.95)
    var99 = historical_var(returns, 0.99)
    assert var99 > var95 > 0
    # Expected shortfall is at least as large as VaR at the same confidence.
    assert expected_shortfall(returns, 0.95) >= var95
    assert expected_shortfall(returns, 0.99) >= var99


def test_parametric_and_monte_carlo_var_agree_on_normal_returns():
    rng = np.random.default_rng(7)
    returns = rng.normal(0.0, 0.01, 5_000)
    para = parametric_var(returns, 0.95)
    mc = monte_carlo_var(returns, 0.95, n_paths=50_000, seed=7)
    # Both estimate the same normal tail; allow 10% relative tolerance.
    assert abs(para - mc) / para < 0.10


def test_kupiec_passes_on_well_calibrated_var():
    returns = generate_market_returns()["equities"].to_numpy()
    var95 = historical_var(returns, 0.95)
    result = backtest_var(returns, var95, 0.95)
    # Historical VaR on its own sample is calibrated by construction.
    assert result["passes_5pct"] is True
    assert result["breaches"] <= 40  # 5% of 500 is 25; allow slack


def test_kupiec_detects_a_bad_var():
    # A VaR of zero is breached on roughly half the days: must fail.
    result = kupiec_test(n_breaches=250, n_obs=500, confidence=0.95)
    assert result["passes_5pct"] is False
    assert result["p_value"] < 0.01


def test_kupiec_zero_breaches_is_valid():
    result = kupiec_test(n_breaches=0, n_obs=500, confidence=0.99)
    assert 0.0 <= result["p_value"] <= 1.0
    assert result["expected_breaches"] == pytest.approx(5.0)


def test_delta_hedge_reduces_pnl_variance():
    result = delta_hedge_effectiveness()
    assert result["hedged_pnl_std"] < result["unhedged_pnl_std"]
    # Daily rebalancing on a 1-year call should remove most variance.
    assert result["hedge_effectiveness"] > 0.5


def test_black_scholes_delta_bounds():
    assert 0.0 <= black_scholes_call_delta(100.0, 100.0, 1.0, 0.02, 0.20) <= 1.0
    # Deep in-the-money call delta is near 1; deep out-of-the-money near 0.
    assert black_scholes_call_delta(200.0, 100.0, 1.0, 0.02, 0.20) > 0.95
    assert black_scholes_call_delta(50.0, 100.0, 1.0, 0.02, 0.20) < 0.05


def test_cashflow_validation_is_accurate():
    pool = generate_cashflow_pool()
    result = cashflow_validation(pool)
    assert result["n_loans"] == 1_000
    # Seeded noise is small, so projected totals track realised totals.
    assert result["mape"] < 0.05
    assert result["within_5pct"] > 0.90


def test_market_returns_shape_and_correlation():
    returns = generate_market_returns()
    assert list(returns.columns) == [
        "equities",
        "rates",
        "credit",
        "fx",
        "commodities",
    ]
    assert len(returns) == 500
    # Mild positive cross-asset correlation by construction.
    corr = returns["equities"].corr(returns["credit"])
    assert 0.0 < corr < 0.6


def test_build_var_hedging_section_renders():
    section = build_var_hedging_section()
    assert "VAR, HEDGING & CASH-FLOW" in section
    assert "Kupiec" in section
    assert "hedge effectiveness" in section
    assert "CASH-FLOW" in section
