"""Tests for evaluation metrics (hand-computed cases)."""

from botdetect.evaluation import (
    confusion_matrix,
    evaluate,
    false_positive_rate,
    per_segment_metrics,
    precision_recall_f1,
    roc_auc,
    threshold_sweep,
)


def test_confusion_matrix_hand_computed():
    cm = confusion_matrix([1, 1, 0, 0, 1, 0], [1, 0, 1, 0, 1, 0])
    assert cm == {"tp": 2, "fp": 1, "tn": 2, "fn": 1}


def test_precision_recall_f1_hand_computed():
    precision, recall, f1 = precision_recall_f1({"tp": 2, "fp": 1, "tn": 2, "fn": 1})
    assert abs(precision - 2 / 3) < 1e-9
    assert abs(recall - 2 / 3) < 1e-9
    assert abs(f1 - 2 / 3) < 1e-9


def test_zero_division_guards():
    precision, recall, f1 = precision_recall_f1({"tp": 0, "fp": 0, "tn": 5, "fn": 0})
    assert (precision, recall, f1) == (0.0, 0.0, 0.0)
    assert false_positive_rate({"tp": 0, "fp": 0, "tn": 0, "fn": 0}) == 0.0


def test_roc_auc_perfect_ranking():
    assert roc_auc([0.9, 0.8, 0.2, 0.1], [1, 1, 0, 0]) == 1.0


def test_roc_auc_worst_ranking():
    assert roc_auc([0.1, 0.2, 0.8, 0.9], [1, 1, 0, 0]) == 0.0


def test_roc_auc_random_is_half():
    assert abs(roc_auc([0.5, 0.5, 0.5, 0.5], [1, 0, 1, 0]) - 0.5) < 1e-9


def test_per_segment_slices():
    preds = [1, 1, 0, 0]
    labels = [1, 0, 1, 0]
    segments = ["scraper", "scraper", "human", "human"]
    result = per_segment_metrics(preds, labels, segments)
    assert result["scraper"]["f1"] == 0.667
    assert result["human"]["n"] == 2
    assert result["human"]["false_positives"] == 0


def test_threshold_sweep_monotone_flagged():
    rows = threshold_sweep([0.1, 0.4, 0.6, 0.9], [0, 0, 1, 1])
    flagged = [r["flagged"] for r in rows]
    assert flagged == sorted(flagged, reverse=True)
    assert all(0.0 <= r["f1"] <= 1.0 for r in rows)


def test_evaluate_bundles_all_metrics():
    result = evaluate([0.9, 0.2, 0.8, 0.1], [1, 0, 1, 0],
                      ["scraper", "human", "scraper", "human"], 0.5)
    assert result["precision"] == 1.0
    assert result["recall"] == 1.0
    assert result["roc_auc"] == 1.0
    assert result["false_positive_rate"] == 0.0
    assert "threshold_sweep" in result
