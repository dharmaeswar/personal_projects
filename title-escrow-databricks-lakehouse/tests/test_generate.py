"""Seeded-data generation: counts, planted defects, CDC shape."""
from __future__ import annotations

from title_lakehouse import generate as gen


def test_day1_counts():
    feeds = gen.generate()
    assert len(feeds["orders_day1"]) == 64  # 60 orders + 3 dups + 1 bad amount
    assert len(feeds["escrow"]) == 60
    assert len(feeds["parcels"]) == 60
    assert len(feeds["recordings"]) == 42  # 40 + 2 ghost orders
    assert len(feeds["orders_cdc_day2"]) == 10  # 5 updates + 4 inserts + 1 delete
    assert len(feeds["orders_cdc_day3"]) == 5  # 3 updates + 2 inserts


def test_day3_schema_evolution_column_present():
    feeds = gen.generate()
    assert "wire_fraud_hold_flag" in feeds["orders_cdc_day3"].columns
    assert "wire_fraud_hold_flag" not in feeds["orders_cdc_day2"].columns
    assert feeds["orders_cdc_day3"]["wire_fraud_hold_flag"].sum() == 1


def test_deterministic_seed():
    a = gen.generate(42)["orders_day1"]
    b = gen.generate(42)["orders_day1"]
    assert a.equals(b)
