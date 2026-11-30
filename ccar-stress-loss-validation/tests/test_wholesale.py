"""Tests for the wholesale & small-business credit-loss validation module."""

import numpy as np
import pandas as pd
import pytest

from ccar_validation.data import train_test_split
from ccar_validation.wholesale import (
    SEGMENTS,
    WholesaleChampionModel,
    build_wholesale_section,
    cecl_lifetime_loss,
    generate_wholesale_portfolio,
    grade_calibration_pvalue,
    rating_migration_stability,
    scorecard_calibration_by_grade,
    scorecard_rank_ordering,
    segment_outcome_analysis,
    segment_sensitivity,
    validate_wholesale_model,
)


@pytest.fixture(scope="module")
def portfolio():
    return generate_wholesale_portfolio()


@pytest.fixture(scope="module")
def fitted(portfolio):
    train, test = train_test_split(portfolio)
    model = WholesaleChampionModel().fit(train)
    current = generate_wholesale_portfolio(seed=123)
    return model, train, test, portfolio, current


def test_portfolio_shape_and_segments(portfolio):
    assert set(portfolio["segment"].unique()) == set(SEGMENTS)
    assert len(portfolio) == 8_000
    assert portfolio["rating_grade"].between(1, 10).all()
    assert portfolio["defaulted"].isin([0, 1]).all()
    assert portfolio["observed_loss_rate"].between(0, 1).all()


def test_model_predicts_valid_loss_rates(fitted):
    model, _, test, _, _ = fitted
    pred = model.predict(test)
    assert len(pred) == len(test)
    assert ((pred >= 0) & (pred <= 1)).all()
    pd_pred = model.predict_pd(test)
    assert ((pd_pred > 0) & (pd_pred < 1)).all()


def test_scorecard_gini_above_half(fitted):
    model, _, test, _, _ = fitted
    gini = scorecard_rank_ordering(model, test)
    assert (gini["gini"] > 0.50).all()
    assert (gini["defaults"] > 0).all()


def test_calibration_grades_monotone(fitted):
    model, _, test, _, _ = fitted
    calib = scorecard_calibration_by_grade(model, test)
    assert len(calib) >= 8
    assert np.all(np.diff(calib["predicted_pd"].to_numpy()) > 0)
    # Observed default rates rise with the grade too (allowing one noisy grade).
    observed = calib["observed_default_rate"].to_numpy()
    assert np.sum(np.diff(observed) < 0) <= 2


def test_rating_migration_stability(fitted):
    _, train, _, _, current = fitted
    stab = rating_migration_stability(train, current)
    assert stab["rating_grade_psi"] < 0.10
    assert abs(stab["grade_1_4_share_ref"] - stab["grade_1_4_share_cur"]) < 0.05


def test_outcome_analysis_beats_benchmark(fitted):
    model, _, test, _, _ = fitted
    outcomes = segment_outcome_analysis(model, test)
    assert (outcomes["mae"] < outcomes["benchmark_mae"]).all()


def test_cecl_coverage_in_band(fitted):
    model, _, _, portfolio, _ = fitted
    cecl = cecl_lifetime_loss(model, portfolio)
    assert ((cecl["coverage"] >= 0.80) & (cecl["coverage"] <= 1.25)).all()


def test_sensitivity_monotone_and_ordered(fitted):
    model, _, test, _, _ = fitted
    sens = segment_sensitivity(model, test)
    for seg in SEGMENTS:
        vals = sens[sens["segment"] == seg].sort_values("unemployment_rate")[
            "mean_forecast_loss_rate"
        ].to_numpy()
        assert np.all(np.diff(vals) > 0)
    slopes = {}
    for seg in SEGMENTS:
        vals = sens[sens["segment"] == seg].sort_values("unemployment_rate")[
            "mean_forecast_loss_rate"
        ].to_numpy()
        slopes[seg] = (vals[-1] - vals[0]) / 8.0
    assert slopes["small_business"] > slopes["c_and_i"] > slopes["cre"]


def test_calibration_binomial_low_default_grades_pass(fitted):
    # The old fixed [0.5x, 2x] ratio band failed grades 2-4 by
    # construction: expected defaults 0.07 / 0.39 / 1.62, so zero observed
    # defaults is the likely outcome, not miscalibration. The exact
    # binomial test must pass those grades, and must still flag a real
    # miscalibration (0 defaults out of 1000 loans at PD 5%).
    assert grade_calibration_pvalue(75, 0, 0.001) > 0.05
    assert grade_calibration_pvalue(166, 0, 0.0024) > 0.05
    assert grade_calibration_pvalue(311, 0, 0.0052) > 0.05
    assert grade_calibration_pvalue(1000, 0, 0.05) < 0.05
    assert grade_calibration_pvalue(100, 50, 0.05) < 0.05


def test_all_validation_checks_pass(fitted):
    model, train, test, portfolio, current = fitted
    checks = validate_wholesale_model(model, train, test, portfolio, current)
    assert len(checks) == 8
    failed = [c for c in checks if c["status"] != "pass"]
    assert not failed, failed


def test_section_renders(fitted):
    model, train, test, portfolio, current = fitted
    section = build_wholesale_section(model, train, test, portfolio, current)
    assert "WHOLESALE & SMALL-BUSINESS" in section
    assert "scorecard_rank_ordering_gini" in section
    assert "scorecard_calibration_by_grade" in section
    assert "rating_migration_stability" in section
    assert "cecl_lifetime_coverage" in section
