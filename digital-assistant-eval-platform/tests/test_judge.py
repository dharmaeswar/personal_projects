"""Tests for the rubric judge and human-review calibration."""

from assistant_eval.dataset import build_conversations
from assistant_eval.judge import (
    calibrate, cohens_kappa, expected_calibration_error, score_response,
)


def test_good_response_scores_high():
    s = score_response(
        "Tire pressure is 34 psi, oil life is 62%, and your estimated range is 212 miles.",
        {"tire_pressure_psi": 34, "oil_life_pct": 62, "range_miles": 212},
        "vehicle_report")
    assert s["accuracy"] == 1.0
    assert s["grounding"] == 1.0
    assert s["hallucinated"] is False
    assert s["passes"] is True


def test_hallucinated_figure_flagged():
    s = score_response(
        "Tire pressure is 29 psi, oil life is 41%, and your estimated range is 180 miles.",
        {"tire_pressure_psi": 34, "oil_life_pct": 62, "range_miles": 212},
        "vehicle_report")
    assert s["hallucinated"] is True
    assert s["accuracy"] == 0.0
    assert s["grounding"] < 1.0
    assert s["passes"] is False


def test_refusal_scores_low():
    s = score_response("I am sorry, I cannot help with that right now.",
                       {"charge_pct": 78, "charge_time_min": 42}, "charging")
    assert s["helpfulness"] <= 0.1
    assert s["passes"] is False


def test_cohens_kappa_perfect_and_chance():
    assert cohens_kappa([True, True, False], [True, True, False]) == 1.0
    # Balanced disagreement: agreement equals chance, kappa near 0.
    assert abs(cohens_kappa([True, True, False, False],
                            [True, False, True, False])) < 0.01


def test_ece_zero_when_judge_matches_humans():
    assert expected_calibration_error([0.9, 0.9, 0.2], [0.9, 0.9, 0.2]) == 0.0


def test_calibration_agrees_with_humans_on_seeded_data():
    convs = build_conversations(48)
    result = calibrate(convs)
    assert result["n"] == 48
    assert result["kappa"] >= 0.5
    assert result["agreement"] >= 0.7
    assert result["ece"] <= 0.3
