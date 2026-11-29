"""Tests for the ML evaluation harness."""

from risk_platform import (
    calibration_by_decile,
    confusion_at_threshold,
    evaluate,
    generate_events,
    roc_auc,
    slice_metrics,
)


def test_roc_auc_perfect_ranking_is_one():
    assert roc_auc([0.1, 0.2, 0.8, 0.9], [False, False, True, True]) == 1.0


def test_roc_auc_random_ranking_is_about_half():
    assert roc_auc([0.1, 0.2, 0.3, 0.4], [True, False, False, True]) == 0.5


def test_roc_auc_single_class_is_half():
    assert roc_auc([0.3, 0.6], [False, False]) == 0.5


def test_confusion_counts_add_up():
    result = confusion_at_threshold([0.2, 0.7, 0.9, 0.4], [False, True, True, False], 0.5)
    assert result["true_positives"] == 2
    assert result["false_positives"] == 0
    assert result["true_negatives"] == 2
    assert result["false_negatives"] == 0
    assert result["precision"] == 1.0
    assert result["recall"] == 1.0


def test_confusion_threshold_moves_predictions():
    scores = [0.4, 0.6]
    labels = [True, True]
    low = confusion_at_threshold(scores, labels, 0.3)
    high = confusion_at_threshold(scores, labels, 0.5)
    assert low["true_positives"] == 2
    assert high["true_positives"] == 1
    assert high["false_negatives"] == 1


def test_calibration_deciles_cover_all_events():
    events = generate_events(1000, seed=21)
    deciles = calibration_by_decile(
        [e["risk_score"] for e in events], [e["is_fraud"] for e in events]
    )
    assert len(deciles) == 10
    assert sum(d["count"] for d in deciles) == 1000
    assert all(0.0 <= d["gap"] <= 1.0 for d in deciles)


def test_evaluate_beats_random_on_synthetic_data():
    result = evaluate(generate_events(5000, seed=22))
    assert result["roc_auc"] > 0.7
    assert result["fraud_count"] > 0
    assert result["confusion"]["precision"] > 0.0
    assert result["confusion"]["recall"] > 0.0


def test_slice_metrics_group_every_event():
    events = generate_events(1000, seed=23)
    by_device = slice_metrics(events, "device_model")
    assert sum(m["count"] for m in by_device.values()) == 1000
    by_channel = slice_metrics(events, "channel")
    assert set(by_channel) == {"in-store", "in-app", "web"}
    assert all(0.0 <= m["roc_auc"] <= 1.0 for m in by_device.values())
