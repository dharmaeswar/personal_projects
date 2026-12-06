"""Tests for the market-risk module (VaR, sensitivities, stress, report)."""

import csv
import json
import math

import pytest

from model_validation_suite.market_risk import (
    Portfolio,
    Position,
    daily_exposure_report,
    run_all_scenarios,
    worst_scenario,
    write_report_json,
    write_scenario_csv,
)
from model_validation_suite.market_risk.portfolio import ASSET_CLASSES
from model_validation_suite.market_risk.stress import STRESS_SCENARIOS, apply_scenario


def _positions():
    return [
        Position("rates book", "rates", 10_000_000, dv01=10_000),
        Position("equities book", "equities", 5_000_000, delta=50_000, vega=1_000),
        Position("fx book", "fx", 2_000_000, delta=20_000),
    ]


def _returns():
    # 20 seeded daily returns; worst is -3.0%, best +2.5%.
    return [
        0.010, -0.005, 0.002, -0.030, 0.015, -0.012, 0.004, 0.008,
        -0.001, 0.020, -0.018, 0.006, -0.007, 0.011, -0.002, 0.003,
        0.025, -0.009, 0.001, -0.014,
    ]


def test_position_rejects_unknown_asset_class():
    with pytest.raises(ValueError):
        Position("bad", "commodities", 1_000_000)


def test_position_rejects_zero_market_value():
    with pytest.raises(ValueError):
        Position("zero", "rates", 0)


def test_portfolio_rejects_empty_positions():
    with pytest.raises(ValueError):
        Portfolio([])


def test_market_value_and_exposure_split():
    pf = Portfolio(_positions(), daily_returns=_returns())
    assert pf.market_value == 17_000_000
    assert pf.exposure_by_asset_class() == {
        "rates": 10_000_000,
        "equities": 5_000_000,
        "fx": 2_000_000,
    }


def test_sensitivities_aggregate():
    pf = Portfolio(_positions(), daily_returns=_returns())
    assert pf.sensitivities() == {"dv01": 10_000, "delta": 70_000, "vega": 1_000}


def test_what_if_rates_shock_uses_dv01_only():
    pf = Portfolio(_positions(), daily_returns=_returns())
    result = pf.what_if(rate_bp=100.0)
    # Only the rates book has DV01: 10,000 * 100 = $1,000,000.
    assert result["total"] == pytest.approx(1_000_000)
    assert result["by_position"]["rates book"] == pytest.approx(1_000_000)
    assert result["by_position"]["equities book"] == pytest.approx(0.0)


def test_what_if_equity_shock_uses_delta_only():
    pf = Portfolio(_positions(), daily_returns=_returns())
    result = pf.what_if(equity_pct=-10.0)
    assert result["total"] == pytest.approx(-500_000)
    assert result["by_position"]["equities book"] == pytest.approx(-500_000)


def test_historical_var_95_nearest_rank():
    pf = Portfolio(_positions(), daily_returns=_returns())
    # Sorted P&Ls (MV $17m): worst -510,000 (-3.0%), then -306,000 ...
    # 95% VaR, N=20: idx = int(0.05*20) - 1 = 0 -> worst P&L.
    assert pf.historical_var(0.95) == pytest.approx(510_000)


def test_historical_var_99_at_least_95():
    pf = Portfolio(_positions(), daily_returns=_returns())
    assert pf.historical_var(0.99) >= pf.historical_var(0.95)


def test_expected_shortfall_at_least_var():
    pf = Portfolio(_positions(), daily_returns=_returns())
    assert pf.expected_shortfall(0.95) >= pf.historical_var(0.95)
    # 95% ES with N=20: tail is the single worst P&L, $510,000.
    assert pf.expected_shortfall(0.95) == pytest.approx(510_000)


def test_expected_shortfall_rejects_bad_confidence():
    pf = Portfolio(_positions(), daily_returns=_returns())
    with pytest.raises(ValueError):
        pf.expected_shortfall(1.5)


def test_parametric_var_95_formula():
    pf = Portfolio(_positions(), daily_returns=_returns())
    std = math.sqrt(sum((r - sum(_returns()) / 20) ** 2 for r in _returns()) / 19)
    expected = (1.6448536269514722 * std) * 17_000_000
    assert pf.parametric_var(0.95) == pytest.approx(expected, rel=1e-9)


def test_parametric_var_rejects_unsupported_confidence():
    pf = Portfolio(_positions(), daily_returns=_returns())
    with pytest.raises(ValueError):
        pf.parametric_var(0.90)


def test_var_without_returns_raises():
    pf = Portfolio(_positions())
    with pytest.raises(ValueError):
        pf.historical_var()


def test_apply_scenario_rejects_unknown_name():
    pf = Portfolio(_positions(), daily_returns=_returns())
    with pytest.raises(ValueError):
        apply_scenario(pf, "not_a_scenario")


def test_stress_scenarios_cover_all_five_asset_classes():
    assert set(ASSET_CLASSES) == {"rates", "equities", "fx", "securitized", "crypto"}
    assert "combined_shock" in STRESS_SCENARIOS


def test_combined_shock_math():
    pf = Portfolio(_positions(), daily_returns=_returns())
    combined = apply_scenario(pf, "combined_shock")
    # rates +100bp (+$1,000,000) + equities -20% (-$1,000,000)
    # + FX -10% (-$200,000) + vol +10pts (+$10,000) = -$190,000.
    assert combined["total_pnl"] == pytest.approx(-190_000)
    assert combined["pnl_by_asset_class"]["fx"] == pytest.approx(-200_000)


def test_worst_scenario_is_the_rate_drop():
    pf = Portfolio(_positions(), daily_returns=_returns())
    worst = worst_scenario(pf)
    # Rates -100bp loses $1,000,000 of DV01; the equity sell-off ties it,
    # and the stable sort keeps the earlier scenario (rates_down) first.
    assert worst["scenario"] == "rates_down_100bp"
    assert worst["total_pnl"] == pytest.approx(-1_000_000)


def test_run_all_scenarios_sorted_worst_first():
    pf = Portfolio(_positions(), daily_returns=_returns())
    results = run_all_scenarios(pf)
    assert len(results) == len(STRESS_SCENARIOS)
    totals = [r["total_pnl"] for r in results]
    assert totals == sorted(totals)


def test_daily_report_totals_and_worst_scenario():
    pf = Portfolio(_positions(), daily_returns=_returns())
    report = daily_exposure_report(pf, confidence=0.95)
    assert report["market_value"] == 17_000_000
    assert report["var"] == pytest.approx(510_000)
    assert report["var_as_pct_of_market_value"] == pytest.approx(510_000 / 17_000_000)
    assert report["worst_scenario"] == "rates_down_100bp"
    assert report["worst_scenario_pnl"] == pytest.approx(-1_000_000)
    assert len(report["scenarios"]) == len(STRESS_SCENARIOS)


def test_report_json_and_csv_round_trip(tmp_path):
    pf = Portfolio(_positions(), daily_returns=_returns())
    report = daily_exposure_report(pf, confidence=0.95)
    json_path = tmp_path / "daily_exposure.json"
    csv_path = tmp_path / "daily_exposure.csv"
    write_report_json(report, json_path)
    write_scenario_csv(report, csv_path)
    loaded = json.loads(json_path.read_text())
    assert loaded["var"] == pytest.approx(510_000)
    rows = list(csv.reader(csv_path.open()))
    assert rows[0] == ["scenario", "total_pnl"]
    assert len(rows) == len(STRESS_SCENARIOS) + 1
    combined_row = [r for r in rows[1:] if r[0] == "combined_shock"][0]
    assert float(combined_row[1]) == pytest.approx(-190_000)
