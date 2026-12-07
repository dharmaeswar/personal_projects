"""Tests for capital.var_risk (Millennium Quant Risk Researcher extension)."""

import math

import pytest

from capital.trades import Trade, build_book
from capital.var_risk import (
    backtest_var,
    book_pnl_series,
    expected_shortfall,
    factor_attribution,
    historical_var,
    pnl_explain,
    risk_summary,
    run_scenarios,
    scenario_pnl,
    simulate_factor_returns,
)


def _single_trade():
    return [Trade("T1", "Equities", "equity", "option", 10_000_000.0,
                  0.0, 1.0, 0.32, 50_000.0)]


def test_factor_returns_seeded_and_shaped():
    days = simulate_factor_returns(252, seed=11)
    assert len(days) == 252
    assert set(days[0]) == {"rates", "fx", "equity", "credit", "commodity"}
    again = simulate_factor_returns(252, seed=11)
    assert days == again
    assert simulate_factor_returns(252, seed=12) != days


def test_var_monotone_in_confidence_and_es_above_var():
    pnl = book_pnl_series(build_book())
    assert len(pnl) == 252
    v95 = historical_var(pnl, 0.95)
    v99 = historical_var(pnl, 0.99)
    assert v99 >= v95 > 0
    assert expected_shortfall(pnl, 0.95) >= v95
    assert expected_shortfall(pnl, 0.99) >= v99


def test_var_rejects_bad_inputs():
    with pytest.raises(ValueError):
        historical_var([], 0.95)
    with pytest.raises(ValueError):
        historical_var([1.0, -2.0], 1.0)


def test_pnl_explain_parts_sum_to_total():
    book = build_book()
    day = simulate_factor_returns(5, seed=3)[0]
    out = pnl_explain(book, day, seed=5)
    parts = out["carry"] + sum(out["factors"].values()) + out["residual"]
    assert parts == pytest.approx(out["total"], rel=1e-9)
    assert set(out["factors"]) == {"rates", "fx", "equity", "credit", "commodity"}


def test_factor_attribution_sums_to_one():
    shares = factor_attribution(build_book())
    assert sum(shares.values()) == pytest.approx(1.0, rel=1e-9)
    assert all(0.0 <= v <= 1.0 for v in shares.values())
    # Commodities carry a large factor share (high vol x full sensitivity),
    # rates the smallest (swap sensitivity 0.08 damps the rates factor).
    assert shares["commodity"] > shares["rates"]
    assert shares["fx"] > shares["rates"]


def test_scenario_signs_on_single_long_trade():
    book = _single_trade()  # long equity option, notional +$10m
    assert scenario_pnl(book, {"equity": -0.10}) < 0
    assert scenario_pnl(book, {"equity": 0.10}) > 0
    assert scenario_pnl(book, {"rates": 0.05}) == 0.0  # wrong factor: no effect


def test_combined_stress_is_worst_on_single_trade():
    book = _single_trade()
    scenarios = run_scenarios(book)
    assert set(scenarios) == {"Rates +100bp", "Equities -10%",
                              "Credit spreads +200bp", "Commodities -15%",
                              "USD +5% (FX)", "Combined stress"}
    assert scenarios["Combined stress"] == pytest.approx(
        scenarios["Equities -10%"], rel=1e-9)


def test_backtest_breach_rate_in_reasonable_band():
    pnl = book_pnl_series(build_book())
    result = backtest_var(pnl, 0.95)
    assert result["tested"] == 192
    assert 0.0 <= result["breach_rate"] <= 0.15


def test_risk_summary_shape_and_values():
    summary = risk_summary()
    assert summary["days"] == 252
    assert summary["var_99"] >= summary["var_95"] > 0
    assert summary["es_95"] >= summary["var_95"]
    assert abs(sum(summary["factor_attribution"].values()) - 1.0) < 1e-9
    assert len(summary["scenarios"]) == 6
    assert summary["backtest_95"]["tested"] == 192
    assert math.isfinite(summary["mean_daily_pnl"])
    assert summary["std_daily_pnl"] > 0
