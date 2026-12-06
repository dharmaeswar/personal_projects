"""Tests for the model-monitoring module (PSI / KS drift checks)."""

import math

import pytest

from model_validation_suite.monitoring import (
    drift_check,
    ks_statistic,
    monitor_models,
    monitoring_report,
    population_stability_index,
)


def test_psi_identical_distributions_is_zero():
    baseline = [float(i) for i in range(100)]
    assert population_stability_index(baseline, list(baseline)) == pytest.approx(0.0)


def test_psi_known_value_with_pinned_bins():
    # Baseline split 50/50 across the edge at 5; current split 90/10.
    # PSI = 0.4*ln(1.8) + 0.4*ln(5) = 0.8789...
    baseline = [0.0] * 50 + [10.0] * 50
    current = [0.0] * 90 + [10.0] * 10
    psi = population_stability_index(baseline, current, edges=[5.0])
    assert psi == pytest.approx(0.8789, abs=1e-3)


def test_psi_grows_with_shift():
    baseline = [float(i) for i in range(200)]
    small_shift = [x + 2.0 for x in baseline]
    big_shift = [x + 40.0 for x in baseline]
    assert population_stability_index(baseline, small_shift) < \
        population_stability_index(baseline, big_shift)
    assert population_stability_index(baseline, small_shift) >= 0.0


def test_psi_rejects_empty_samples():
    with pytest.raises(ValueError):
        population_stability_index([], [1.0, 2.0])
    with pytest.raises(ValueError):
        population_stability_index([1.0, 2.0], [])


def test_ks_identical_samples_is_zero():
    assert ks_statistic([0.0, 1.0, 2.0], [0.0, 1.0, 2.0]) == 0.0


def test_ks_disjoint_samples_is_one():
    assert ks_statistic([0.0, 0.0, 0.0], [1.0, 1.0, 1.0]) == 1.0


def test_ks_known_value():
    # ECDFs differ by 0.5 at x = 1 (a reaches 1.0, b is still at 0.5).
    assert ks_statistic([0.0, 1.0], [0.0, 2.0]) == pytest.approx(0.5)


def test_ks_rejects_empty_samples():
    with pytest.raises(ValueError):
        ks_statistic([], [1.0])


def test_drift_check_pass_warn_breach():
    baseline = [float(i) for i in range(200)]
    assert drift_check(baseline, list(baseline))["status"] == "pass"
    mild = [x + 15.0 for x in baseline]
    assert drift_check(baseline, mild)["status"] == "warn"
    severe = [x + 60.0 for x in baseline]
    assert drift_check(baseline, severe)["status"] == "breach"


def test_drift_check_reports_scores():
    verdict = drift_check([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 2.0, 3.0])
    assert verdict["psi"] == pytest.approx(0.0)
    assert verdict["ks"] == pytest.approx(0.0)
    assert set(verdict) == {"psi", "ks", "status"}


def test_monitor_models_only_shared_models():
    baseline = {"rates": [1.0, 2.0, 3.0], "fx": [1.0, 2.0, 3.0]}
    current = {"rates": [1.0, 2.0, 3.0]}
    results = monitor_models(baseline, current)
    assert list(results) == ["rates"]
    assert results["rates"]["status"] == "pass"


def test_monitoring_report_counts_and_breaches():
    results = {
        "rates": {"psi": 0.02, "ks": 0.03, "status": "pass"},
        "fx": {"psi": 0.15, "ks": 0.08, "status": "warn"},
        "equity": {"psi": 0.40, "ks": 0.30, "status": "breach"},
    }
    summary = monitoring_report(results)
    assert summary == {
        "models": 3,
        "pass": 1,
        "warn": 1,
        "breach": 1,
        "breaches": [{"model": "equity", "psi": 0.40, "ks": 0.30}],
    }


def test_psi_never_negative_on_random_samples():
    import random

    rng = random.Random(7)
    baseline = [rng.gauss(0, 1) for _ in range(500)]
    current = [rng.gauss(0.2, 1.1) for _ in range(500)]
    assert population_stability_index(baseline, current) >= 0.0
    assert math.isfinite(population_stability_index(baseline, current))
