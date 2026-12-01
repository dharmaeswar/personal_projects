"""Tests for the A/B experiment simulation and statistics."""

import numpy as np

from recsys.experiment import (analyse_experiment, cuped_adjust,
                               simulate_experiment, welch_test)


def test_simulation_is_balanced_and_seeded():
    a = simulate_experiment(n_users=1000, seed=42)
    b = simulate_experiment(n_users=1000, seed=42)
    assert a.equals(b)
    assert set(a["treatment"].unique()) == {0, 1}
    # Roughly 50/50 assignment (stratified within quartiles).
    assert 0.45 < a["treatment"].mean() < 0.55
    assert (a["clicks"] <= a["impressions"]).all()
    assert (a["purchases"] <= a["clicks"]).all()


def test_welch_test_detects_a_large_known_difference():
    rng = np.random.default_rng(0)
    control = rng.normal(0.10, 0.02, size=2000)
    treatment = rng.normal(0.13, 0.02, size=2000)
    res = welch_test(control, treatment)
    assert res["significant"] is True
    assert res["p_value"] < 0.001
    assert res["ci_low"] > 0  # CI excludes zero
    assert abs(res["diff"] - 0.03) < 0.005


def test_welch_test_does_not_flag_identical_distributions():
    rng = np.random.default_rng(1)
    a = rng.normal(0.10, 0.02, size=2000)
    b = rng.normal(0.10, 0.02, size=2000)
    res = welch_test(a, b)
    assert res["significant"] is False
    assert res["ci_low"] < 0 < res["ci_high"]


def test_cuped_reduces_variance_when_covariate_is_predictive():
    rng = np.random.default_rng(2)
    n = 2000
    pre = rng.beta(2, 14, size=n)
    # Outcome strongly correlated with the pre-period covariate.
    ctr = 0.05 + 0.8 * pre + rng.normal(0, 0.01, size=n)
    df = __import__("pandas").DataFrame(
        {"ctr": ctr, "pre_period_ctr": pre})
    adjusted = cuped_adjust(df, "ctr")
    assert np.var(adjusted) < np.var(ctr)
    # CUPED adjustment preserves the mean.
    assert abs(adjusted.mean() - ctr.mean()) < 1e-9


def test_analyse_experiment_returns_complete_results():
    df = simulate_experiment(n_users=2000)
    results = analyse_experiment(df)
    assert results["n_control"] + results["n_treatment"] == 2000
    assert "ctr" in results and "conversion_rate" in results
    assert "revenue_per_user" in results
    assert set(results["guardrails"]) == {"conversion_rate",
                                          "revenue_per_user"}
    assert "sequential_monitoring_note" in results
    # The simulated treatment lift is positive, so CTR should be up.
    assert results["ctr"]["diff"] > 0
