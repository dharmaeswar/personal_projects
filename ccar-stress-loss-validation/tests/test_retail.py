"""Tests for the retail credit-loss forecasting validation module."""

import numpy as np
import pandas as pd
import pytest

from ccar_validation.data import train_test_split
from ccar_validation.retail import (
    SEGMENTS,
    RetailChampionModel,
    build_retail_section,
    cecl_lifetime_loss,
    generate_retail_portfolio,
    segment_outcome_analysis,
    segment_sensitivity,
    validate_retail_model,
    vintage_loss_curve,
)


@pytest.fixture(scope="module")
def portfolio():
    return generate_retail_portfolio()


@pytest.fixture(scope="module")
def fitted(portfolio):
    train, test = train_test_split(portfolio)
    model = RetailChampionModel().fit(train)
    return model, train, test


def test_portfolio_shape_and_segments(portfolio):
    assert len(portfolio) == 10_000
    assert set(portfolio["segment"].unique()) == set(SEGMENTS)
    for col in ("months_on_book", "origination_year", "observed_loss_rate",
                "defaulted", "fico_score", "ltv"):
        assert col in portfolio.columns
    assert portfolio["months_on_book"].between(1, 60).all()


def test_portfolio_is_deterministic():
    a = generate_retail_portfolio()
    b = generate_retail_portfolio()
    pd.testing.assert_frame_equal(a, b)


def test_card_losses_exceed_mortgage_losses(portfolio):
    means = portfolio.groupby("segment")["observed_loss_rate"].mean()
    assert means["credit_card"] > means["auto"] > means["mortgage"]


def test_champion_beats_benchmark_overall(fitted):
    model, _, test = fitted
    outcomes = segment_outcome_analysis(model, test)
    assert (outcomes["mae"] < outcomes["benchmark_mae"]).all()


def test_champion_beats_benchmark_per_segment(fitted):
    model, _, test = fitted
    outcomes = segment_outcome_analysis(model, test)
    for _, row in outcomes.iterrows():
        assert row["mae"] < row["benchmark_mae"], row["segment"]


def test_vintage_curve_card_peaks_13_to_24(portfolio):
    curve = vintage_loss_curve(portfolio)
    pivot = curve.pivot(index="months_on_book", columns="segment",
                        values="mean_loss_rate")
    assert str(pivot["credit_card"].idxmax()) == "13-24"


def test_vintage_curve_mortgage_lowest_every_bucket(portfolio):
    curve = vintage_loss_curve(portfolio)
    pivot = curve.pivot(index="months_on_book", columns="segment",
                        values="mean_loss_rate")
    assert (pivot["mortgage"] < pivot["credit_card"]).all()
    assert (pivot["mortgage"] < pivot["auto"]).all()


def test_sensitivity_monotone_per_segment(fitted):
    model, _, test = fitted
    sens = segment_sensitivity(model, test)
    for seg in SEGMENTS:
        vals = sens[sens["segment"] == seg].sort_values(
            "unemployment_rate")["mean_forecast_loss_rate"].to_numpy()
        assert np.all(np.diff(vals) > 0), seg


def test_sensitivity_card_steeper_than_mortgage(fitted):
    model, _, test = fitted
    sens = segment_sensitivity(model, test)
    slopes = {}
    for seg in SEGMENTS:
        vals = sens[sens["segment"] == seg].sort_values(
            "unemployment_rate")["mean_forecast_loss_rate"].to_numpy()
        slopes[seg] = (vals[-1] - vals[0]) / 8.0
    assert slopes["credit_card"] > slopes["auto"] > slopes["mortgage"]


def test_cecl_coverage_in_band(fitted, portfolio):
    model, _, _ = fitted
    cecl = cecl_lifetime_loss(model, portfolio)
    assert ((cecl["coverage"] >= 0.80) & (cecl["coverage"] <= 1.25)).all()


def test_all_retail_checks_pass(fitted, portfolio):
    model, train, test = fitted
    checks = validate_retail_model(model, train, test, portfolio)
    assert len(checks) == 4
    failed = [c for c in checks if c["status"] != "pass"]
    assert not failed, failed


def test_build_retail_section_names_segments(fitted, portfolio):
    model, train, test = fitted
    section = build_retail_section(model, train, test, portfolio)
    for seg in ("credit_card", "auto", "mortgage"):
        assert seg in section
    assert "[PASS]" in section
    assert "[FAIL]" not in section
