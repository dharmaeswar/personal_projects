"""Tests for the rating methodology scorecard module."""

import math

import pytest

from scorecard import (
    FACTOR_WEIGHTS,
    GRADE_BANDS,
    GRADE_PD,
    GRADES,
    assess_issuer,
    calibration_check,
    discriminatory_power,
    documentation_summary,
    generate_synthetic_issuers,
    grade_for_score,
    score_issuer,
    scorecard_validation_report,
    simulate_scorecard_outcomes,
    stability_psi,
)


def flat_scores(value):
    return {factor: value for factor in FACTOR_WEIGHTS}


def test_weights_sum_to_one_and_pds_monotonic():
    assert math.isclose(sum(FACTOR_WEIGHTS.values()), 1.0)
    pds = [GRADE_PD[g] for g in GRADES]
    assert pds == sorted(pds)
    assert all(0.0 < p < 1.0 for p in pds)
    floors = [floor for floor, _ in GRADE_BANDS]
    assert floors == sorted(floors, reverse=True)


def test_weighted_score_and_contributions_replicate():
    scores = flat_scores(80.0)
    scores["leverage"] = 40.0  # 0.25 weight: pulls score down by 10
    result = score_issuer(scores)
    assert result["score"] == pytest.approx(70.0)
    assert result["contributions"]["leverage"] == pytest.approx(10.0)
    assert sum(result["contributions"].values()) == pytest.approx(result["score"])


def test_grade_band_boundaries_are_inclusive():
    assert grade_for_score(100.0) == "Aaa"
    assert grade_for_score(90.0) == "Aaa"
    assert grade_for_score(89.99) == "Aa"
    assert grade_for_score(72.0) == "Baa"
    assert grade_for_score(71.99) == "Ba"
    assert grade_for_score(0.0) == "Ca"
    with pytest.raises(ValueError):
        grade_for_score(100.01)
    with pytest.raises(ValueError):
        grade_for_score(-1.0)


def test_assess_issuer_reports_grade_pd_and_extreme_factors():
    scores = flat_scores(75.0)
    scores["governance"] = 30.0
    scores["liquidity"] = 95.0
    result = assess_issuer(scores)
    assert result["grade"] == grade_for_score(result["score"])
    assert result["predicted_pd"] == GRADE_PD[result["grade"]]
    assert result["weakest_factor"] == "governance"
    assert result["strongest_factor"] == "liquidity"


def test_score_issuer_rejects_bad_inputs():
    with pytest.raises(ValueError):
        score_issuer({"leverage": 50.0})  # missing factors
    extra = flat_scores(50.0)
    extra["momentum"] = 50.0
    with pytest.raises(ValueError):
        score_issuer(extra)
    with pytest.raises(ValueError):
        score_issuer(flat_scores(101.0))
    bad_weights = dict(FACTOR_WEIGHTS, leverage=0.50)  # no longer sums to 1
    with pytest.raises(ValueError):
        score_issuer(flat_scores(50.0), weights=bad_weights)


def test_calibration_green_when_observed_matches_predicted():
    # Grade Baa PD is 0.4%: 4 defaults in 1000 is exactly on prediction.
    records = [{"grade": "Baa", "defaulted": i < 4} for i in range(1000)]
    (row,) = calibration_check(records)
    assert row["observed_rate"] == pytest.approx(0.004)
    assert row["z_score"] == pytest.approx(0.0, abs=1e-9)
    assert row["p_value"] == pytest.approx(1.0)
    assert row["light"] == "GREEN"


def test_calibration_red_when_defaults_far_above_predicted():
    # Grade B PD is 3.5%: 30 defaults in 200 (15%) is far above prediction.
    records = [{"grade": "B", "defaulted": i < 30} for i in range(200)]
    (row,) = calibration_check(records)
    assert row["z_score"] > 1.96
    assert row["p_value"] < 0.05
    assert row["light"] == "RED"


def test_calibration_small_grade_not_tested_and_unknown_grade_rejected():
    records = [{"grade": "Ca", "defaulted": True} for _ in range(3)]
    (row,) = calibration_check(records)
    assert row["light"] == "NOT TESTED"
    with pytest.raises(ValueError):
        calibration_check([{"grade": "ZZZ", "defaulted": False}])


def test_discriminatory_power_perfect_and_useless_ranking():
    scores = [10.0, 20.0, 80.0, 90.0]
    perfect = discriminatory_power(scores, [True, True, False, False])
    assert perfect["auc"] == 1.0
    assert perfect["gini"] == 1.0
    reversed_ranking = discriminatory_power(scores, [False, False, True, True])
    assert reversed_ranking["auc"] == 0.0
    assert reversed_ranking["gini"] == -1.0
    no_defaults = discriminatory_power(scores, [False] * 4)
    assert no_defaults["auc"] == 0.5 and no_defaults["gini"] == 0.0
    with pytest.raises(ValueError):
        discriminatory_power([1.0], [True, False])


def test_stability_psi_zero_when_identical_and_flags_big_shift():
    baseline = {"Aaa": 10, "Aa": 20, "A": 30, "Baa": 40}
    same = stability_psi(baseline, dict(baseline))
    assert same["psi"] == pytest.approx(0.0, abs=1e-12)
    assert same["interpretation"] == "stable"
    shifted = stability_psi(baseline, {"Baa": 10, "Ba": 30, "B": 40, "Caa": 20})
    assert shifted["psi"] > 0.25
    assert shifted["interpretation"] == "unstable"
    with pytest.raises(ValueError):
        stability_psi({}, baseline)
    with pytest.raises(ValueError):
        stability_psi({"ZZZ": 5}, baseline)


def test_documentation_summary_pins_down_methodology():
    doc = documentation_summary()
    assert set(doc["factors"]) == set(FACTOR_WEIGHTS)
    assert math.isclose(
        sum(f["weight"] for f in doc["factors"].values()), 1.0
    )
    assert doc["calibrated_pd_12m"] == GRADE_PD
    assert [b["grade"] for b in doc["grade_bands_min_score_inclusive"]] == GRADES
    assert doc["limitations"]  # honest scope is documented, not empty
    assert "synthetic" in doc["methodology"].lower()


def test_synthetic_pipeline_is_deterministic_and_self_consistent():
    issuers_a = generate_synthetic_issuers(n=400, seed=42)
    issuers_b = generate_synthetic_issuers(n=400, seed=42)
    assert issuers_a == issuers_b
    assessments, records = simulate_scorecard_outcomes(issuers_a, seed=7)
    assert len(assessments) == len(records) == 400
    for a in assessments:
        assert a["grade"] == grade_for_score(a["score"])
        assert a["predicted_pd"] == GRADE_PD[a["grade"]]
    report = scorecard_validation_report(
        issuers_a, seed=7, baseline_counts={"A": 100, "Baa": 200, "Ba": 100}
    )
    assert sum(report["grade_counts"].values()) == 400
    assert report["verdict"] in ("PASS", "FAIL")
    assert (report["verdict"] == "FAIL") == bool(report["flags"])
    assert report["documentation"]["version"]
