"""Tests for abuse-signal triage scoring, scale estimates and detector evaluation."""

from safetyint.triage import (
    SIGNAL_CATEGORIES,
    estimate_scale,
    evaluate_detector,
    generate_signals,
    priority_band,
    triage_score,
    triage_signals,
)


def test_triage_score_rises_with_ratio_and_severity():
    low = triage_score(10.0, 10.0, 2, 0.0)
    high_ratio = triage_score(20.0, 10.0, 2, 0.0)
    high_severity = triage_score(10.0, 10.0, 5, 0.0)
    assert high_ratio > low
    assert high_severity > low
    assert low == 2.0


def test_triage_score_floors_falling_trend():
    # A steep falling slope cannot push the factor below 0.5.
    assert triage_score(10.0, 10.0, 4, -0.9) == 2.0
    assert triage_score(10.0, 10.0, 4, -0.2) == 3.2


def test_priority_bands():
    assert priority_band(20.0).startswith("P1")
    assert priority_band(15.0).startswith("P1")
    assert priority_band(10.0).startswith("P2")
    assert priority_band(8.0).startswith("P2")
    assert priority_band(4.0).startswith("P3")


def test_generate_signals_repeatable_and_drifted():
    first = generate_signals()
    second = generate_signals()
    assert first == second
    drifted = first["agent-tool-misuse"]
    assert sum(drifted[8:]) / 4 > 2.0 * sum(drifted[:6]) / 6
    assert set(first) == set(SIGNAL_CATEGORIES)


def test_triage_ranks_drifted_category_first():
    ranked = triage_signals(generate_signals())
    assert ranked[0]["category"] == "agent-tool-misuse"
    assert ranked[0]["priority"].startswith("P1")
    assert ranked[0]["growth_ratio"] > 1.8
    assert ranked[0]["latest_z"] > 2.0
    assert [r["category"] for r in ranked] == sorted(
        [r["category"] for r in ranked],
        key=lambda c: next(
            r["score"] for r in ranked if r["category"] == c
        ),
        reverse=True,
    )


def test_triage_rows_cover_all_categories():
    ranked = triage_signals(generate_signals())
    assert {r["category"] for r in ranked} == set(SIGNAL_CATEGORIES)
    assert all(r["projected_3mo"] > 0 for r in ranked)


def test_estimate_scale_flat_and_growing():
    assert estimate_scale(100.0, 0.0, 3) == 300.0
    # 100 + 10, 100 + 20, 100 + 30 = 360.
    assert estimate_scale(100.0, 10.0, 3) == 360.0
    # Falling growth projects at the current level.
    assert estimate_scale(100.0, -5.0, 3) == 300.0


def test_evaluate_detector_precision_recall_coverage():
    decisions = [
        {"flagged": True, "true_positive": True},
        {"flagged": True, "true_positive": True},
        {"flagged": True, "true_positive": False},
        {"flagged": False, "true_positive": True},
        {"flagged": False, "true_positive": False},
    ]
    result = evaluate_detector(decisions)
    assert result["precision"] == 0.667
    assert result["recall"] == 0.667
    assert result["coverage"] == 0.6
    assert result["efficiency_per_100"] == 66.7


def test_evaluate_detector_empty_and_no_flags():
    assert evaluate_detector([]) == {
        "precision": 0.0,
        "recall": 0.0,
        "coverage": 0.0,
        "efficiency_per_100": 0.0,
    }
    result = evaluate_detector(
        [{"flagged": False, "true_positive": True}] * 3
    )
    assert result["precision"] == 0.0
    assert result["recall"] == 0.0
    assert result["coverage"] == 0.0


def test_evaluate_detector_perfect_method():
    decisions = [
        {"flagged": True, "true_positive": True},
        {"flagged": True, "true_positive": True},
        {"flagged": False, "true_positive": False},
    ]
    result = evaluate_detector(decisions)
    assert result["precision"] == 1.0
    assert result["recall"] == 1.0
    assert result["efficiency_per_100"] == 100.0
