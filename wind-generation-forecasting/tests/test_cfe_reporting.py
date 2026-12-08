"""Tests for the CFE reporting layer."""

import numpy as np
import pandas as pd
import pytest

from wind_forecast.cfe_reporting import (
    build_portfolio_frame,
    cfe_quality_checks,
    cfe_report,
    monthly_cfe_summary,
    semantic_model,
)
from wind_forecast.data import generate_wind_farm_data
from wind_forecast.load import generate_load_data


@pytest.fixture(scope="module")
def portfolio():
    wind = generate_wind_farm_data(days=60, seed=42)
    load = generate_load_data(days=60, seed=123)
    return build_portfolio_frame(wind, load)


def test_portfolio_shape_and_columns(portfolio):
    assert len(portfolio) == 60 * 24
    assert list(portfolio.columns) == [
        "timestamp",
        "load_mw",
        "wind_mw",
        "solar_mw",
        "hydro_mw",
        "grid_mw",
        "cfe_mwh",
        "cfe_pct",
    ]


def test_cfe_pct_bounded_and_weighted(portfolio):
    clean = portfolio.dropna(subset=["cfe_pct"])
    assert ((clean["cfe_pct"] >= 0) & (clean["cfe_pct"] <= 100)).all()
    # Monthly figure is energy-weighted, not a mean of hourly percentages.
    summary = monthly_cfe_summary(portfolio)
    first = summary.iloc[0]
    assert first["cfe_pct"] == pytest.approx(
        100.0 * first["renewable_mwh"] / first["total_load_mwh"]
    )
    assert 0.0 < first["cfe_pct"] < 100.0


def test_reconciliation_sources_sum_to_load(portfolio):
    clean = portfolio.dropna(subset=["cfe_pct"])
    total = clean[["wind_mw", "solar_mw", "hydro_mw", "grid_mw"]].sum(axis=1)
    assert (abs(total - clean["load_mw"]) < 0.01).all()


def test_solar_zero_at_night_and_positive_at_noon(portfolio):
    night = portfolio[portfolio["timestamp"].dt.hour == 2]["solar_mw"]
    noon = portfolio[portfolio["timestamp"].dt.hour == 12]["solar_mw"]
    assert (night == 0).all()
    assert (noon > 0).all()


def test_quality_checks_pass_on_clean_feed():
    # A feed with no telemetry gaps at all (missing_rate=0) must pass.
    wind = generate_wind_farm_data(days=30, seed=42, missing_rate=0.0)
    load = generate_load_data(days=30, seed=123)
    clean = build_portfolio_frame(wind, load)
    checks = cfe_quality_checks(clean)
    assert checks["missing_hours"] == 0
    assert checks["quarantined_rows"] == 0
    assert checks["passed"]


def test_quality_checks_quarantine_bad_rows(portfolio):
    bad = portfolio.copy()
    valid = bad.dropna(subset=["cfe_pct"]).index
    first, second = valid[0], valid[1]
    bad.loc[first, "grid_mw"] = -5.0  # breaks reconciliation and the range rule
    bad.loc[second, "cfe_pct"] = 140.0
    checks = cfe_quality_checks(bad)
    baseline = cfe_quality_checks(portfolio)["quarantined_rows"]
    assert not checks["passed"]
    assert checks["quarantined_rows"] == baseline + 2
    reasons = " ".join(checks["quarantined"]["quarantine_reasons"])
    assert "negative grid_mw" in reasons
    assert "CFE % outside 0-100" in reasons


def test_missing_scada_hours_lower_coverage(portfolio):
    summary = monthly_cfe_summary(portfolio)
    # Seeded SCADA gaps lower overall coverage below 100% (some months
    # may individually have no gaps, so check the total, not each month).
    assert summary["complete_hours"].sum() < summary["total_hours"].sum()
    assert (summary["coverage_pct"] <= 100.0).all()
    assert (summary["coverage_pct"] > 90.0).all()


def test_semantic_model_has_shared_measures():
    model = semantic_model()
    assert "CFE %" in model["measures"]
    assert "Total Load MWh" in model["measures"]
    assert "Coverage %" in model["measures"]
    assert "PortfolioHourly" in model["tables"]
    assert model["refresh"]["schedule"] == "daily 06:00"


def test_report_states_reconciliation_and_lineage(portfolio):
    text = cfe_report(portfolio)
    assert "Reconciliation" in text
    assert "CFE" in text
    assert "Lineage" in text
    assert "coverage" in text


def test_build_is_deterministic():
    wind = generate_wind_farm_data(days=30, seed=42)
    load = generate_load_data(days=30, seed=123)
    first = build_portfolio_frame(wind, load)
    second = build_portfolio_frame(wind, load)
    pd.testing.assert_frame_equal(first, second)
