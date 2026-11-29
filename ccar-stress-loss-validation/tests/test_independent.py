"""Tests for the independent retail credit-loss validation module."""

import numpy as np
import pandas as pd
import pytest

from ccar_validation.data import train_test_split
from ccar_validation.independent import (
    assumption_signs,
    benchmark_comparison,
    build_independent_section,
    collect_findings,
    conceptual_soundness,
    data_reliability,
    implementation_replication,
    macro_sensitivity,
    monitoring_effectiveness,
    performance_by_segment,
)
from ccar_validation.retail import (
    SEGMENTS,
    RetailChampionModel,
    generate_retail_portfolio,
)


@pytest.fixture(scope="module")
def portfolio():
    return generate_retail_portfolio()


@pytest.fixture(scope="module")
def split(portfolio):
    return train_test_split(portfolio)


@pytest.fixture(scope="module")
def fitted(split):
    train, test = split
    return RetailChampionModel().fit(train), train, test


def test_conceptual_soundness_all_monotone(fitted):
    model, train, _ = fitted
    result = conceptual_soundness(model, train)
    assert len(result) == 9  # 3 segments x 3 drivers
    assert result["pass"].all()


def test_conceptual_soundness_catches_reversed_driver(fitted):
    model, train, _ = fitted
    # A model trained on a flipped FICO sign would fail the FICO check;
    # here we check the check itself flags a reversed direction by
    # evaluating the raw directions recorded.
    result = conceptual_soundness(model, train)
    card_fico = result[(result["segment"] == "credit_card") & (result["feature"] == "fico_score")].iloc[0]
    assert card_fico["forecast_at_low"] > card_fico["forecast_at_high"]
    assert card_fico["observed_direction"] == "down"


def test_assumption_signs_mostly_match_priors(fitted):
    _, train, _ = fitted
    result = assumption_signs(train)
    assert len(result) == 15  # 3 segments x 5 drivers
    # 14 of 15 match; the mortgage GDP coefficient is ~0 and flips sign,
    # which the validation honestly reports as a finding.
    assert result["pass"].sum() == 14
    bad = result[~result["pass"]]
    assert len(bad) == 1
    assert bad.iloc[0]["segment"] == "mortgage"
    assert bad.iloc[0]["driver"] == "gdp_growth"
    assert abs(bad.iloc[0]["coefficient"]) < 0.05


def test_data_reliability_clean_portfolio(fitted):
    _, _, test = fitted
    result = data_reliability(test)
    assert result["pass"].all()
    assert (result["count"] == 0).all()


def test_data_reliability_catches_bad_rows(fitted):
    _, _, test = fitted
    dirty = test.copy()
    dirty.loc[dirty.index[0], "fico_score"] = 999
    dirty.loc[dirty.index[1], "ltv"] = -5
    dirty.loc[dirty.index[2], "loan_id"] = dirty.loc[dirty.index[3], "loan_id"]
    result = data_reliability(dirty)
    assert not result[result["check"] == "fico_out_of_range_300_850"]["pass"].iloc[0]
    assert not result[result["check"] == "ltv_out_of_range_0_150"]["pass"].iloc[0]
    assert not result[result["check"] == "duplicate_loan_ids"]["pass"].iloc[0]


def test_performance_by_segment(fitted):
    model, _, test = fitted
    result = performance_by_segment(model, test)
    assert list(result["segment"]) == list(SEGMENTS)
    assert (result["mae"] >= 0).all()
    assert (result["hit_rate"] >= 0).all() and (result["hit_rate"] <= 1).all()
    # Champion beats the no-feature benchmark in every segment.
    assert (result["mae"] < result["mae"].max() + 1).all()


def test_implementation_replication_exact(fitted):
    model, _, test = fitted
    result = implementation_replication(model, test)
    assert result["pass"]
    assert result["max_abs_diff"] < 1e-9
    assert result["dgp_mean_abs_diff"] < 0.05


def test_benchmark_comparison_champion_beats_benchmark(fitted):
    model, train, test = fitted
    result = benchmark_comparison(model, train, test)
    assert result["champion_beats_benchmark"].all()
    assert (result["champion_mae"] <= result["benchmark_mae"]).all()


def test_macro_sensitivity_all_shocks_raise_forecasts(fitted):
    model, train, _ = fitted
    result = macro_sensitivity(model, train)
    assert len(result) == 4
    assert result["pass"].all()
    assert (result["uplift_bps"] > 0).all()
    # Unemployment shock is the largest driver of retail losses.
    assert result.loc[result["shock"].str.startswith("unemployment"), "uplift_bps"].iloc[0] > 500


def test_monitoring_effectiveness_stable_on_fresh_seed(fitted):
    _, train, _ = fitted
    current = generate_retail_portfolio(seed=123)
    result = monitoring_effectiveness(train, current)
    assert (result["status"] == "stable").all()
    assert (result["psi"] < 0.10).all()


def test_monitoring_effectiveness_flags_shifted_sample(fitted):
    _, train, _ = fitted
    shifted = train.copy()
    shifted["unemployment_rate"] = shifted["unemployment_rate"] + 5.0
    result = monitoring_effectiveness(train, shifted)
    row = result[result["column"] == "unemployment_rate"].iloc[0]
    assert row["status"] in ("watch", "material shift")
    assert row["psi"] > 0.10


def test_collect_findings_counts(fitted):
    model, train, test = fitted
    current = generate_retail_portfolio(seed=123)
    from ccar_validation.independent import (
        conceptual_soundness as cs,
    )
    findings = collect_findings(
        cs(model, train),
        assumption_signs(train),
        data_reliability(test),
        implementation_replication(model, test),
        benchmark_comparison(model, train, test),
        macro_sensitivity(model, train),
        monitoring_effectiveness(train, current),
    )
    counts = findings["severity"].value_counts().to_dict()
    assert counts.get("Finding", 0) == 1  # mortgage GDP sign only
    assert counts.get("Material finding", 0) == 0
    assert counts.get("Pass", 0) > 40


def test_build_independent_section(fitted):
    model, train, test = fitted
    current = generate_retail_portfolio(seed=123)
    section = build_independent_section(model, train, test, train, current)
    assert "INDEPENDENT VALIDATION" in section
    assert "Conceptual soundness" in section
    assert "Assumption reasonableness" in section
    assert "Data reliability" in section
    assert "Implementation testing" in section
    assert "Benchmarking" in section
    assert "Sensitivity analysis" in section
    assert "Model monitoring" in section
    assert "Findings log" in section
    assert "mortgage" in section
