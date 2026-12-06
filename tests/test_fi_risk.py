"""Tests for the fixed-income portfolio risk engine."""

import math
import os

import pytest

from fi_risk import (Bond, Portfolio, ZeroCurve, bootstrap_curve,
                     load_portfolio, run_scenarios, historical_var,
                     capital_summary, build_report, render_text,
                     decompose_scenario_pnl, risk_driver_attribution,
                     backtest_dv01)
from fi_risk.scenarios import SCENARIOS

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TENORS = [0.5, 1, 2, 3, 5, 7, 10, 20, 30]
PAR_YIELDS = [0.0380, 0.0390, 0.0395, 0.0400, 0.0410, 0.0420, 0.0430,
              0.0450, 0.0460]


@pytest.fixture(scope="module")
def curve():
    return bootstrap_curve(TENORS, PAR_YIELDS)


@pytest.fixture(scope="module")
def portfolio():
    return Portfolio(load_portfolio(os.path.join(HERE, "data",
                                                "portfolio.csv")))


def test_bootstrap_recovers_par_yields(curve):
    # A par bond priced off the bootstrapped curve must reprice at 100.
    for tenor, par_yield in zip(TENORS, PAR_YIELDS):
        bond = Bond(f"par-{tenor}", "Treasury", 1_000_000, par_yield,
                    tenor)
        assert bond.price(curve) == pytest.approx(100.0, abs=0.05)


def test_zero_rates_rise_with_tenor(curve):
    rates = [curve.zero_rate(t) for t in TENORS]
    assert rates == sorted(rates)
    assert 0.03 < rates[0] < 0.05
    assert 0.04 < rates[-1] < 0.05


def test_discount_factor_falls_with_time(curve):
    assert curve.discount_factor(1) > curve.discount_factor(10)
    assert curve.discount_factor(10) > curve.discount_factor(30)
    assert curve.discount_factor(0.5) == pytest.approx(
        1.0 / (1.0 + curve.zero_rate(0.5) / 2.0), rel=1e-9)


def test_price_at_par_when_coupon_equals_yield(curve):
    bond = Bond("t10", "Treasury", 1_000_000, 0.0430, 10)
    assert bond.price(curve) == pytest.approx(100.0, abs=0.5)


def test_ytm_round_trips_price(curve):
    bond = Bond("ig10", "Investment Grade Corporate", 1_000_000, 0.055,
                10, spread_bp=150)
    price = bond.price(curve)
    assert bond.ytm(price) == pytest.approx(
        curve.zero_rate(10) + 0.015, abs=0.01)


def test_duration_positive_and_sensible(curve):
    short = Bond("s", "Treasury", 1_000_000, 0.04, 2)
    long = Bond("l", "Treasury", 1_000_000, 0.04, 30)
    assert 1.0 < short.effective_duration(curve) < 2.0
    assert 10.0 < long.effective_duration(curve) < 30.0
    assert long.effective_duration(curve) > short.effective_duration(curve)


def test_convexity_positive(curve):
    bond = Bond("c", "Treasury", 1_000_000, 0.043, 10)
    assert bond.effective_convexity(curve) > 0


def test_dv01_scales_with_face(curve):
    small = Bond("s", "Treasury", 1_000_000, 0.043, 10)
    big = Bond("b", "Treasury", 10_000_000, 0.043, 10)
    assert big.dv01(curve) == pytest.approx(10 * small.dv01(curve),
                                            rel=1e-9)


def test_key_rate_durations_sum_to_duration(curve):
    bond = Bond("k", "Investment Grade Corporate", 1_000_000, 0.05, 10,
                spread_bp=100)
    krds = bond.key_rate_durations(curve)
    assert sum(krds.values()) == pytest.approx(
        bond.effective_duration(curve), abs=0.5)
    assert krds["5-10y"] > krds["0-2y"]


def test_portfolio_loads_twenty_bonds(portfolio):
    assert len(portfolio.bonds) == 20
    sectors = {b.sector for b in portfolio.bonds}
    assert sectors == {"Treasury", "Investment Grade Corporate",
                       "Agency MBS", "Municipal"}


def test_portfolio_market_value_reasonable(portfolio, curve):
    mv = portfolio.market_value(curve)
    face = sum(b.face for b in portfolio.bonds)
    assert 0.85 * face < mv < 1.15 * face
    assert mv > 0


def test_portfolio_duration_between_bonds(portfolio, curve):
    durations = [b.effective_duration(curve) for b in portfolio.bonds]
    agg = portfolio.aggregate_duration(curve)
    assert min(durations) < agg < max(durations)


def test_sector_weights_sum_to_one(portfolio, curve):
    breakdown = portfolio.sector_breakdown(curve)
    assert sum(e["weight"] for e in breakdown.values()) == pytest.approx(
        1.0, abs=1e-9)
    assert sum(e["count"] for e in breakdown.values()) == 20


def test_parallel_up_loses_money(portfolio, curve):
    results = run_scenarios(portfolio, curve)
    by_name = {r["name"]: r for r in results}
    assert by_name["Parallel +100bp"]["pnl"] < 0
    assert by_name["Parallel -100bp"]["pnl"] > 0
    # A long-only book loses about DV01 x 100bp on a parallel rise.
    expected = -portfolio.aggregate_dv01(curve) * 100
    assert by_name["Parallel +100bp"]["pnl"] == pytest.approx(
        expected, rel=0.15)


def test_spread_widening_loses_money(portfolio, curve):
    results = run_scenarios(portfolio, curve)
    by_name = {r["name"]: r for r in results}
    assert by_name["Credit spreads +50bp"]["pnl"] < 0
    assert by_name["Credit spreads +100bp"]["pnl"] < \
        by_name["Credit spreads +50bp"]["pnl"]
    assert by_name["Credit spreads +200bp (severe)"]["pnl"] < \
        by_name["Credit spreads +100bp"]["pnl"]


def test_results_sorted_worst_first(portfolio, curve):
    results = run_scenarios(portfolio, curve)
    pnls = [r["pnl"] for r in results]
    assert pnls == sorted(pnls)
    assert len(results) == 9


def test_mbs_prepayment_surge_loses_money(portfolio, curve):
    results = run_scenarios(portfolio, curve)
    by_name = {r["name"]: r for r in results}
    assert by_name["MBS prepayment surge"]["pnl"] < 0


def test_var_ordering(portfolio, curve):
    var = historical_var(portfolio, curve)
    assert var["var_99"] >= var["var_95"] > 0
    assert var["es_99"] >= var["var_99"]
    assert var["es_95"] >= var["var_95"]
    assert 0 < var["var_99_pct"] < 0.05


def test_var_is_deterministic(portfolio, curve):
    first = historical_var(portfolio, curve)
    second = historical_var(portfolio, curve)
    assert first == second


def test_capital_summary_covers(portfolio, curve):
    results = run_scenarios(portfolio, curve)
    cap = capital_summary(portfolio, curve, results)
    assert cap["requirement"] > 0
    assert cap["worst_rate_loss"] > 0
    assert cap["spread_stress_loss"] > 0
    assert cap["coverage_ratio"] > 0
    assert cap["worst_rate_scenario"] == "Parallel +100bp"


def test_report_renders(portfolio, curve):
    results = run_scenarios(portfolio, curve)
    var = historical_var(portfolio, curve)
    cap = capital_summary(portfolio, curve, results)
    report = build_report(portfolio, curve, results, var, cap)
    text = render_text(report)
    assert "FIXED-INCOME PORTFOLIO RISK REPORT" in text
    assert "Parallel +100bp" in text
    assert "Coverage ratio" in text
    assert report["market_value"] == pytest.approx(
        portfolio.market_value(curve), rel=1e-9)


def test_curve_shift_shapes(curve):
    steep = curve.shifted(bps=100, shape="steepener")
    assert steep.zero_rate(1) < curve.zero_rate(1)
    assert steep.zero_rate(30) > curve.zero_rate(30)
    flat = curve.shifted(bps=100, shape="flattener")
    assert flat.zero_rate(1) > curve.zero_rate(1)
    assert flat.zero_rate(30) < curve.zero_rate(30)
    with pytest.raises(ValueError):
        curve.shifted(bps=100, shape="sideways")


def test_decomposition_reconciles(portfolio, curve):
    spec = SCENARIOS["Rates -100bp + spreads +50bp"]
    parts = decompose_scenario_pnl(portfolio, curve, spec)
    assert parts["rate_pnl"] + parts["spread_pnl"] \
        + parts["interaction_pnl"] == pytest.approx(parts["total_pnl"],
                                                    rel=1e-9)
    by_name = {r["name"]: r for r in run_scenarios(portfolio, curve)}
    assert parts["total_pnl"] == pytest.approx(
        by_name["Rates -100bp + spreads +50bp"]["pnl"], rel=1e-9)


def test_pure_rate_scenario_has_no_spread_leg(portfolio, curve):
    parts = decompose_scenario_pnl(portfolio, curve,
                                   SCENARIOS["Parallel +100bp"])
    assert parts["spread_pnl"] == pytest.approx(0.0, abs=1e-6)
    assert parts["interaction_pnl"] == pytest.approx(0.0, abs=1e-6)
    assert parts["total_pnl"] < 0


def test_pure_spread_scenario_has_no_rate_leg(portfolio, curve):
    parts = decompose_scenario_pnl(portfolio, curve,
                                   SCENARIOS["Credit spreads +100bp"])
    assert parts["rate_pnl"] == pytest.approx(0.0, abs=1e-6)
    assert parts["total_pnl"] < 0


def test_driver_attribution_sums(portfolio, curve):
    attr = risk_driver_attribution(portfolio, curve)
    assert attr["total_rate_dv01"] == pytest.approx(
        portfolio.aggregate_dv01(curve), rel=1e-4)
    assert attr["total_spread_dv01"] > 0
    for value in attr["spread_dv01_by_sector"].values():
        assert value > 0
    assert set(attr["spread_dv01_by_sector"]) == {
        "Treasury", "Investment Grade Corporate", "Agency MBS",
        "Municipal"}


def test_backtest_is_deterministic_and_accurate(portfolio, curve):
    first = backtest_dv01(portfolio, curve)
    second = backtest_dv01(portfolio, curve)
    assert first == second
    assert first["days"] == 60
    assert first["sign_accuracy"] >= 0.9
    # DV01 predicts repriced P&L closely for small parallel moves.
    assert first["mean_abs_error"] < 0.05 * portfolio.aggregate_dv01(curve) * 6
    assert first["worst_daily_loss"] < 0


def test_report_renders_attribution(portfolio, curve):
    from fi_risk import risk_driver_attribution as drivers
    results = run_scenarios(portfolio, curve)
    var = historical_var(portfolio, curve)
    cap = capital_summary(portfolio, curve, results)
    attribution = {
        "drivers": drivers(portfolio, curve),
        "combined_decomposition": decompose_scenario_pnl(
            portfolio, curve, SCENARIOS["Rates -100bp + spreads +50bp"]),
        "backtest": backtest_dv01(portfolio, curve),
    }
    report = build_report(portfolio, curve, results, var, cap,
                          attribution=attribution)
    text = render_text(report)
    assert "Risk-driver attribution" in text
    assert "Combined scenario decomposition" in text
    assert "DV01 backtest" in text
