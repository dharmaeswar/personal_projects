import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from financial_crimes_model import (  # noqa: E402
    Case,
    choose_threshold,
    classify,
    documentation_summary,
    evaluate,
    load_cases,
    monitoring_summary,
    score_case,
    threshold_sweep,
)

HIGH = Case("H1", 40000, 0.95, 8, 0.9, 3, 1)
LOW = Case("L1", 200, 0.0, 1, 0.0, 0, 0)
MID = Case("M1", 9000, 0.5, 4, 0.3, 1, 0)
CASES = [HIGH, LOW, MID, Case("H2", 30000, 0.9, 7, 0.8, 2, 1)]


def test_high_scores_above_low():
    assert score_case(HIGH) > score_case(LOW)


def test_scores_are_probabilities():
    assert all(0 <= score_case(case) <= 1 for case in CASES)


def test_classify_high_and_low():
    assert classify(HIGH) == 1
    assert classify(LOW) == 0


def test_evaluate_counts():
    result = evaluate(CASES, 0.65)
    assert result["tp"] + result["fp"] + result["fn"] + result["tn"] == 4


def test_evaluate_metrics_in_range():
    result = evaluate(CASES, 0.65)
    for key in ("precision", "recall", "f1", "false_positive_rate", "alert_rate"):
        assert 0 <= result[key] <= 1


def test_threshold_sweep_length():
    assert len(threshold_sweep(CASES, [0.3, 0.5, 0.7, 0.9])) == 4


def test_higher_threshold_never_adds_alerts():
    rows = threshold_sweep(CASES, [0.2, 0.5, 0.8])
    assert rows[0]["alert_rate"] >= rows[1]["alert_rate"] >= rows[2]["alert_rate"]


def test_choose_threshold_respects_recall_floor():
    chosen = choose_threshold(CASES, [0.3, 0.5, 0.65, 0.8, 0.95], min_recall=0.5)
    assert chosen["recall"] >= 0.5


def test_choose_threshold_rejects_impossible_floor():
    with pytest.raises(ValueError):
        choose_threshold([LOW], [0.99], min_recall=1.0)


def test_monitoring_summary():
    result = monitoring_summary(CASES, 0.65)
    assert result["cases"] == 4
    assert 0 <= result["alert_rate"] <= 1
    assert result["max_score"] >= result["mean_score"]


def test_documentation_names_synthetic_limit():
    text = documentation_summary(CASES)
    assert "Synthetic" in text
    assert "human review" in text


def test_invalid_cash_ratio_rejected():
    with pytest.raises(ValueError):
        score_case(Case("X", 100, 1.5, 1, 0.0, 0, 0))


def test_invalid_threshold_rejected():
    with pytest.raises(ValueError):
        classify(HIGH, 1.2)


def test_load_cases(tmp_path):
    path = tmp_path / "cases.csv"
    path.write_text(
        "case_id,amount,cash_ratio,velocity_1h,corridor_risk,prior_alerts,label\n"
        "A,1000,0.2,2,0.1,0,0\nB,2000,0.8,6,0.7,1,\n",
        encoding="utf-8",
    )
    cases = load_cases(path)
    assert len(cases) == 2
    assert cases[0].label == 0
    assert cases[1].label is None


def test_unlabelled_evaluation_rejected():
    with pytest.raises(ValueError):
        evaluate([Case("U", 100, 0.0, 0, 0.0, 0, None)])
