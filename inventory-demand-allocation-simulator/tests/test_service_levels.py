import numpy as np
import pandas as pd
import pytest

from inventory_ds import data_gen, forecast, service_levels


@pytest.fixture(scope="module")
def history():
    return data_gen.generate_demand_history()


@pytest.fixture(scope="module")
def fc(history):
    return forecast.forecast_all(history)


@pytest.fixture(scope="module")
def table(history, fc):
    return service_levels.service_level_table(history, fc)


def test_safety_stock_rises_with_service_level():
    ss90 = service_levels.safety_stock(10.0, 2.0, 0.90)
    ss95 = service_levels.safety_stock(10.0, 2.0, 0.95)
    ss98 = service_levels.safety_stock(10.0, 2.0, 0.98)
    assert 0 < ss90 < ss95 < ss98


def test_safety_stock_zero_without_variability():
    assert service_levels.safety_stock(0.0, 2.0, 0.95) == 0.0
    assert service_levels.safety_stock(10.0, 0.0, 0.95) == 0.0


def test_expected_shortage_falls_with_service_level():
    s90 = service_levels.expected_shortage_per_cycle(10.0, 2.0, 0.90)
    s95 = service_levels.expected_shortage_per_cycle(10.0, 2.0, 0.95)
    s98 = service_levels.expected_shortage_per_cycle(10.0, 2.0, 0.98)
    assert s90 > s95 > s98 > 0


def test_reorder_point_covers_lead_time_demand():
    rop = service_levels.reorder_point(100.0, 2.0, 25.0)
    assert rop == pytest.approx(225.0)
    assert rop >= 100.0 * 2.0


def test_service_level_table_shape(table):
    # 12 style-regions x 3 service levels.
    assert len(table) == 36
    assert set(table["service_level"]) == {0.90, 0.95, 0.98}
    for col in ("safety_stock_units", "reorder_point_units",
                "expected_shortage_per_cycle", "holding_cost_per_week",
                "expected_stockout_cost_per_cycle", "total_cost"):
        assert (table[col] >= 0).all()


def test_service_level_table_monotone_per_series(table):
    for _, sub in table.groupby(["style", "region"]):
        ordered = sub.sort_values("service_level")
        assert (np.diff(ordered["safety_stock_units"]) > 0).all()
        assert (np.diff(ordered["reorder_point_units"]) > 0).all()
        assert (np.diff(ordered["expected_shortage_per_cycle"]) < 0).all()


def test_recommended_level_minimises_cost(table):
    rec = service_levels.recommended_service_levels(table)
    assert len(rec) == 12
    assert set(rec["recommended_service_level"]) <= {0.90, 0.95, 0.98}
    for _, row in rec.iterrows():
        sub = table[(table["style"] == row["style"]) & (table["region"] == row["region"])]
        assert row["total_cost"] == pytest.approx(sub["total_cost"].min())
