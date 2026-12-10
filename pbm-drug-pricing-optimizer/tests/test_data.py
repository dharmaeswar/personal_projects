"""Tests for the synthetic drug book and SQLite claim store."""

import pandas as pd
import pytest

from pbm_pricing.data import (
    BASELINE_TIER_DISCOUNT,
    build_drug_table,
    baseline_prices,
    claims_to_sqlite,
    spend_by_channel,
    spend_by_tier,
    total_plan_cost_cents,
)


def test_drug_table_shape_and_tiers():
    drugs = build_drug_table()
    assert len(drugs) == 12
    assert sorted(drugs["tier"].unique()) == [1, 2, 3, 4]
    assert drugs["claims"].sum() == 27720
    assert (drugs["floor_cents"] < drugs["awp_cents"]).all()
    assert (drugs["floor_cents"] > 0).all()


def test_baseline_prices_use_tier_discounts():
    drugs = build_drug_table()
    prices = baseline_prices(drugs)
    for (_, row), price in zip(drugs.iterrows(), prices):
        expected = row["awp_cents"] * (1 - BASELINE_TIER_DISCOUNT[int(row["tier"])])
        assert price == pytest.approx(expected)
        assert price > row["floor_cents"]  # baseline is always above the floor


def test_total_cost_matches_manual_sum():
    drugs = build_drug_table()
    prices = baseline_prices(drugs)
    expected = sum(
        r["claims"] * r["qty_per_claim"] * p
        for (_, r), p in zip(drugs.iterrows(), prices)
    )
    assert total_plan_cost_cents(drugs, prices.to_numpy()) == pytest.approx(expected)


def test_sqlite_row_count_and_claims_total():
    drugs = build_drug_table()
    conn = claims_to_sqlite(drugs, months=6)
    n_rows = conn.execute("SELECT COUNT(*) FROM claims").fetchone()[0]
    assert n_rows == 12 * 6
    total = conn.execute("SELECT SUM(claims) FROM claims").fetchone()[0]
    assert total == 27720


def test_spend_by_tier_matches_pandas():
    drugs = build_drug_table()
    conn = claims_to_sqlite(drugs, months=6)
    sql = spend_by_tier(conn)
    prices = baseline_prices(drugs)
    drugs = drugs.assign(price_cents=prices.to_numpy())
    drugs["spend"] = drugs["claims"] * drugs["qty_per_claim"] * drugs["price_cents"]
    expected = drugs.groupby("tier")["spend"].sum()
    for _, row in sql.iterrows():
        assert row["baseline_spend_cents"] == pytest.approx(expected.loc[int(row["tier"])])


def test_spend_by_channel_covers_both_channels():
    drugs = build_drug_table()
    conn = claims_to_sqlite(drugs, months=6)
    sql = spend_by_channel(conn)
    assert sorted(sql["channel"]) == ["mail", "retail"]
    assert sql["claims"].sum() == 27720
    assert (sql["baseline_spend_cents"] > 0).all()


def test_drug_table_is_deterministic():
    pd.testing.assert_frame_equal(build_drug_table(), build_drug_table())
