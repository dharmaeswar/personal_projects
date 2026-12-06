"""Tests for the FP&A module (forecasting, expense plans, variance, cases)."""

import pytest

from risk_reporting.fpa import (
    AccuracyResult,
    BusinessCase,
    ExpenseAssumptions,
    build_business_case,
    commentary,
    expense_plan,
    forecast_accuracy,
    generate_quarterly_pnl,
    mape,
    pl_query,
    quarterly_forecast,
    variance_decomposition,
)


def test_history_covers_eight_quarters_and_four_units():
    rows = generate_quarterly_pnl()
    assert len(rows) == 32
    assert sorted({r.unit for r in rows}) == [
        "Corporate", "Online", "Stores", "Supply Chain"]
    assert sorted({r.quarter for r in rows}) == sorted(
        [f"2024Q{i}" for i in range(1, 5)] + [f"2025Q{i}" for i in range(1, 5)])


def test_history_is_deterministic():
    assert generate_quarterly_pnl() == generate_quarterly_pnl()


def test_gross_profit_is_32pct_of_revenue():
    row = generate_quarterly_pnl()[0]
    assert row.gross_profit_usd_m == round(row.revenue_usd_m * 0.32, 2)


def test_pl_query_returns_known_value_and_rejects_bad_queries():
    rows = generate_quarterly_pnl()
    value = pl_query(rows, "Stores", "revenue_usd_m", "2025Q4")
    assert value > 0
    assert pl_query(rows, "Stores", "gross_profit_usd_m", "2025Q4") == round(
        value * 0.32, 2)
    with pytest.raises(ValueError):
        pl_query(rows, "Stores", "ebitda", "2025Q4")
    with pytest.raises(ValueError):
        pl_query(rows, "Nope", "revenue_usd_m", "2025Q4")
    with pytest.raises(ValueError):
        pl_query(rows, "Stores", "revenue_usd_m", "2027Q1")


def test_expense_plan_applies_volume_rate_and_transport():
    plan = expense_plan(
        100.0,
        ExpenseAssumptions(volume_growth=0.04, rate_change=0.02,
                           transport_cost_usd_m=1.5),
    )
    assert plan == round(100.0 * 1.04 * 1.02 + 1.5, 2)
    assert expense_plan(100.0, ExpenseAssumptions(0.0, 0.0, 0.0)) == 100.0
    with pytest.raises(ValueError):
        expense_plan(-1.0, ExpenseAssumptions(0.0, 0.0, 0.0))


def test_quarterly_forecast_covers_all_units_and_is_positive():
    rows = generate_quarterly_pnl()
    forecasts = quarterly_forecast(rows)
    assert sorted(forecasts) == [
        "Corporate", "Online", "Stores", "Supply Chain"]
    assert all(v > 0 for v in forecasts.values())
    # Online grows fastest in the history, so it forecasts the highest
    # growth over its 2025Q1 base of the four units.
    assert forecasts["Online"] > 190.0


def test_quarterly_forecast_for_2025q4_uses_only_prior_pairs():
    rows = generate_quarterly_pnl()
    forecasts = quarterly_forecast(rows, "2025Q4")
    assert sorted(forecasts) == [
        "Corporate", "Online", "Stores", "Supply Chain"]
    assert all(v > 0 for v in forecasts.values())
    # Stores had a planted volume drop in 2025Q4, so its actual comes in
    # below the forecast built from the three prior YoY pairs.
    actual = pl_query(rows, "Stores", "revenue_usd_m", "2025Q4")
    assert actual < forecasts["Stores"]


def test_forecast_accuracy_and_mape():
    results = forecast_accuracy(
        {"Stores": 500.0, "Online": 200.0},
        {"Stores": 480.0, "Online": 210.0}, "2026Q1")
    assert results[0].unit == "Online"  # sorted by unit
    assert results[0].variance_pct == 5.0
    assert results[1].variance_pct == -4.0
    assert mape(results) == 4.5
    with pytest.raises(ValueError):
        mape([])


def test_variance_decomposition_names_volume_root_cause():
    # Stores-style miss: volume down 10%, rate flat -> VOLUME cause.
    bd = variance_decomposition(
        plan_volume=1_000_000, plan_rate=100.0,
        actual_volume=900_000, actual_rate=100.0)
    assert bd.volume_variance_usd_m == -10.0
    assert bd.rate_variance_usd_m == 0.0
    assert bd.total_variance_usd_m == -10.0
    assert bd.root_cause == "VOLUME"


def test_variance_decomposition_names_rate_root_cause():
    bd = variance_decomposition(
        plan_volume=1_000_000, plan_rate=100.0,
        actual_volume=1_000_000, actual_rate=95.0)
    assert bd.rate_variance_usd_m == -5.0
    assert bd.root_cause == "RATE"


def test_variance_decomposition_mixed_when_balanced():
    bd = variance_decomposition(
        plan_volume=1_000_000, plan_rate=100.0,
        actual_volume=950_000, actual_rate=95.0)
    assert bd.root_cause == "MIXED"


def test_business_case_payback_and_npv():
    case = build_business_case("Test initiative", 6.0, 3.0, horizon_years=3)
    assert case.payback_years == 2.0
    expected_npv = round(
        sum(3.0 / 1.08 ** y for y in range(1, 4)) - 6.0, 2)
    assert case.npv_usd_m == expected_npv
    assert "pilot adoption rate" in case.leading_indicators
    assert "annual opex saved" in case.final_indicators
    assert "payback 2.0 yrs" in case.trigger_summary()
    with pytest.raises(ValueError):
        build_business_case("Bad", 0.0, 3.0)
    with pytest.raises(ValueError):
        build_business_case("Bad", 6.0, 0.0)
    with pytest.raises(ValueError):
        build_business_case("Bad", 6.0, 3.0, horizon_years=0)


def test_commentary_names_worst_miss_and_mape():
    results = [
        AccuracyResult("Stores", "2026Q1", 500.0, 480.0, -4.0, 4.0),
        AccuracyResult("Online", "2026Q1", 200.0, 210.0, 5.0, 5.0),
    ]
    bd = variance_decomposition(1_000_000, 100.0, 900_000, 100.0)
    themes = commentary(results, {"Stores": bd})
    assert themes[0].startswith("Largest forecast miss: Stores")
    assert any("root cause is VOLUME" in t for t in themes)
    assert any("MAPE" in t for t in themes)
