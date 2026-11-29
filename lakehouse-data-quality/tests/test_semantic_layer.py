"""Tests for the governed semantic layer (lakehouse.semantic_layer)."""

import pandas as pd
import pytest

from lakehouse.data import generate_bronze, generate_customers, generate_products
from lakehouse.pipeline import build_gold, build_silver
from lakehouse.semantic_layer import (
    MetricDefinition,
    SemanticLayer,
    default_catalog,
)


@pytest.fixture(scope="module")
def tables():
    bronze = generate_bronze()
    silver, _ = build_silver(
        bronze["orders"], generate_customers(), generate_products()
    )
    gold = build_gold(silver, generate_products())
    return {"silver_orders": silver, "daily_revenue": gold}


@pytest.fixture(scope="module")
def layer():
    return SemanticLayer(default_catalog())


def test_default_catalog_has_six_metrics(layer):
    assert len(layer.names()) == 6
    assert "total_revenue" in layer.names()
    assert "avg_order_value" in layer.names()
    assert "category_revenue_share" in layer.names()
    assert "repeat_customer_rate" in layer.names()


def test_duplicate_registration_rejected(layer):
    with pytest.raises(ValueError, match="already registered"):
        layer.register(
            MetricDefinition(
                name="total_revenue",
                description="dup",
                owner="x",
                grain="daily",
                source_table="daily_revenue",
                measure="sum",
                measure_column="total_revenue",
            )
        )


def test_unknown_measure_rejected():
    with pytest.raises(ValueError, match="unknown measure"):
        MetricDefinition(
            name="bad",
            description="bad",
            owner="x",
            grain="daily",
            source_table="daily_revenue",
            measure="median",
            measure_column="total_revenue",
        )


def test_sum_measure_needs_column():
    with pytest.raises(ValueError, match="needs a measure_column"):
        MetricDefinition(
            name="bad",
            description="bad",
            owner="x",
            grain="daily",
            source_table="daily_revenue",
            measure="sum",
        )


def test_ratio_measure_needs_both_columns():
    with pytest.raises(ValueError, match="needs numerator_column"):
        MetricDefinition(
            name="bad",
            description="bad",
            owner="x",
            grain="daily",
            source_table="daily_revenue",
            measure="ratio",
            numerator_column="total_revenue",
        )


def test_unknown_metric_raises(layer):
    with pytest.raises(KeyError, match="unknown metric"):
        layer.get("not_a_metric")
    with pytest.raises(KeyError, match="unknown metric"):
        layer.compute("not_a_metric", {})


def test_catalog_valid_against_real_tables(layer, tables):
    assert layer.validate(tables) == []


def test_validate_flags_missing_table(layer):
    problems = layer.validate({})
    assert len(problems) == 6
    assert any("missing source table" in p for p in problems)


def test_validate_flags_missing_column(layer, tables):
    broken = dict(tables)
    broken["daily_revenue"] = tables["daily_revenue"].drop(
        columns=["total_revenue"]
    )
    problems = layer.validate(broken)
    assert any("total_revenue" in p for p in problems)


def test_total_revenue_matches_gold_sum(layer, tables):
    result = layer.compute("total_revenue", tables)
    assert abs(result["value"].sum() - tables["daily_revenue"]["total_revenue"].sum()) < 0.01
    assert set(result.columns) == {"category", "region", "value"}


def test_avg_order_value_is_ratio(layer, tables):
    result = layer.compute("avg_order_value", tables)
    gold = tables["daily_revenue"]
    expected = (gold["total_revenue"].sum() / gold["order_count"].sum())
    weighted = (
        (result["value"] * gold.groupby(["category", "region"])["order_count"].sum().values).sum()
        / gold["order_count"].sum()
    )
    assert abs(weighted - expected) < 0.5


def test_category_share_sums_to_one(layer, tables):
    result = layer.compute("category_revenue_share", tables)
    assert abs(result["value"].sum() - 1.0) < 0.001
    assert ((result["value"] >= 0) & (result["value"] <= 1)).all()


def test_repeat_customer_rate_between_zero_and_one(layer, tables):
    result = layer.compute("repeat_customer_rate", tables)
    assert len(result) == 1
    value = result["value"].iloc[0]
    assert 0 <= value <= 1


def test_avg_units_per_order_positive(layer, tables):
    result = layer.compute("avg_units_per_order", tables)
    assert len(result) == 1
    assert result["value"].iloc[0] > 0


def test_compute_missing_table_raises(layer, tables):
    with pytest.raises(ValueError, match="missing source table"):
        layer.compute("total_revenue", {"silver_orders": tables["silver_orders"]})


def test_lineage_traces_to_bronze(layer):
    chain = layer.lineage("total_revenue")
    assert chain[0] == "metric:total_revenue"
    assert chain[1] == "table:daily_revenue"
    assert "table:silver_orders" in chain
    assert "table:bronze_orders" in chain


def test_metric_sql_names_table_and_measure(layer):
    sql = layer.metric_sql("total_revenue")
    assert "FROM daily_revenue" in sql
    assert "SUM(total_revenue)" in sql
    assert "GROUP BY category, region" in sql
    sql = layer.metric_sql("repeat_customer_rate")
    assert "silver_orders" in sql
    assert "repeat_customer_rate" in sql


def test_catalog_report_marks_valid_and_lists_metrics(layer, tables):
    lines = layer.catalog_report(tables)
    text = "\n".join(lines)
    assert "catalog valid: yes (6 metrics)" in text
    for name in layer.names():
        assert name in text
        assert "lineage:" in text


def test_share_with_zero_total_raises(layer):
    empty = pd.DataFrame(
        {
            "order_date": pd.to_datetime([]),
            "category": pd.Series([], dtype=str),
            "region": pd.Series([], dtype=str),
            "order_count": pd.Series([], dtype="int64"),
            "total_revenue": pd.Series([], dtype=float),
        }
    )
    with pytest.raises(ValueError, match="total is zero"):
        layer.compute("category_revenue_share", {"daily_revenue": empty})
