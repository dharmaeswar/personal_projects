import numpy as np
import pandas as pd
import pytest

from inventory_ds import data_gen, demand_planning


@pytest.fixture(scope="module")
def reservations():
    return data_gen.generate_reservations()


def test_reservations_shape(reservations):
    assert set(reservations.columns) >= {
        "reservation_id", "cohort_week", "variant", "option", "region",
        "price", "converted", "weeks_to_order",
    }
    assert reservations["cohort_week"].min() == 0
    assert reservations["cohort_week"].max() == 51
    assert reservations["converted"].isin([0, 1]).all()
    assert (reservations["price"] > 0).all()
    # Thousands of reservations: enough data for per-variant fits.
    assert len(reservations) > 5000


def test_wilson_interval_bounds():
    low, high = demand_planning.wilson_interval(50, 100)
    assert 0.0 <= low < 0.5 < high <= 1.0
    assert demand_planning.wilson_interval(0, 0) == (0.0, 0.0)
    # Small samples get wide intervals; large samples get narrow ones.
    _, high_small = demand_planning.wilson_interval(5, 10)
    low_big, high_big = demand_planning.wilson_interval(500, 1000)
    assert (high_small - 0.0) > (high_big - low_big)


def test_cohort_conversion_rates(reservations):
    table = demand_planning.cohort_conversion(reservations)
    assert len(table) == 52
    assert ((table["conversion_rate"] > 0.3) & (table["conversion_rate"] < 0.9)).all()
    assert (table["ci_low"] <= table["conversion_rate"]).all()
    assert (table["conversion_rate"] <= table["ci_high"]).all()
    # Overall rate is near the generator's base conversion (~0.6).
    overall = reservations["converted"].mean()
    assert 0.5 < overall < 0.7


def test_conversion_by_variant(reservations):
    table = demand_planning.conversion_by_variant(reservations)
    assert len(table) == 12  # 4 variants x 3 options
    # Higher-priced variants convert less often.
    by_variant = table.groupby("variant")["conversion_rate"].mean()
    assert by_variant["style_A"] > by_variant["style_D"]
    # Higher-priced options convert less often within a variant.
    a = table[table["variant"] == "style_A"].set_index("option")["conversion_rate"]
    assert a["standard"] > a["performance"]


def test_conversion_model_backtest(reservations):
    result = demand_planning.fit_conversion_model(reservations)
    assert result["holdout_n"] > 0
    assert result["holdout_accuracy"] > 0.55
    assert 0.5 < result["holdout_auc"] < 1.0
    # Higher price lowers conversion: log-price coefficient is negative.
    assert result["log_price_coefficient"] < 0


def test_price_elasticity_sign_and_magnitude(reservations):
    table = demand_planning.price_elasticity(reservations)
    assert len(table) == 4
    assert (table["elasticity"] < 0).all()
    for _, row in table.iterrows():
        true = data_gen.TRUE_ELASTICITY[row["variant"]]
        # Fitted elasticity recovers the generator's value within tolerance;
        # the step change in the price path is the identifying variation.
        assert abs(row["elasticity"] - true) < 0.7, row
        assert row["r_squared"] > 0.3


def test_demand_change_from_price():
    # A 5% price rise at elasticity -1.4 cuts demand ~7%.
    assert demand_planning.demand_change_from_price(-1.4, 5.0) == pytest.approx(-7.0)
    assert demand_planning.demand_change_from_price(-0.7, -10.0) == pytest.approx(7.0)


def test_expected_orders(reservations):
    conversion = demand_planning.conversion_by_variant(reservations)
    by_variant = conversion.groupby("variant").agg(
        conversion_rate=("conversion_rate", "mean"),
        ci_low=("ci_low", "mean"), ci_high=("ci_high", "mean")).reset_index()
    # Treat the last 4 cohorts as still-open reservations.
    open_res = reservations[reservations["cohort_week"] >= 48]
    expected = demand_planning.expected_orders(open_res, by_variant)
    assert len(expected) == 4
    assert (expected["expected_orders"] > 0).all()
    assert (expected["expected_orders"] <= expected["open_reservations"]).all()
    assert (expected["expected_orders_low"] <= expected["expected_orders"]).all()
    assert (expected["expected_orders"] <= expected["expected_orders_high"]).all()


def test_backtest_conversion(reservations):
    table = demand_planning.backtest_conversion(reservations)
    assert len(table) == 3
    # The price-aware model backtests well even across the mid-year price
    # step (fold 1), where a flat historical rate would be off by ~9 pp.
    assert (table["abs_error"] < 0.05).all()
    assert (table["test_n"] > 500).all()
