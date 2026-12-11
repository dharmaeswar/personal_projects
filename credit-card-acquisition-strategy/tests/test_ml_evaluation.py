from card_strategy.ml_evaluation import (
    calibration_bins, confusion_matrix, evaluate, roc_auc,
    segment_clusters, vintage_backtest)
from card_strategy.portfolio import generate_applications


def test_roc_auc_perfect_and_random():
    assert roc_auc([0.9, 0.8, 0.1, 0.2], [True, True, False, False]) == 1.0
    assert roc_auc([0.5, 0.5], [True, False]) == 0.5


def test_confusion_matrix_counts():
    cm = confusion_matrix([0.9, 0.8, 0.1, 0.2], [True, False, True, False], 0.5)
    assert (cm["tp"], cm["fp"], cm["fn"], cm["tn"]) == (1, 1, 1, 1)
    assert cm["precision"] == 0.5 and cm["recall"] == 0.5


def test_calibration_bins_cover_rows():
    apps = generate_applications(1000, seed=7)
    bins = calibration_bins([a["default_probability"] for a in apps],
                            [a["defaulted"] for a in apps])
    assert sum(b["n"] for b in bins) == 1000


def test_vintage_backtest_cohorts():
    apps = generate_applications(1000, seed=7)
    bt = vintage_backtest(apps, cohorts=5)
    assert len(bt) == 5 and sum(c["n"] for c in bt) == 1000


def test_segment_default_rates_ordered():
    seg = segment_clusters(generate_applications(5000, seed=42))
    assert seg["Prime"]["default_rate"] < seg["Subprime"]["default_rate"]


def test_evaluate_end_to_end():
    result = evaluate(generate_applications(5000, seed=42))
    assert result["n"] == 5000
    assert 0.5 < result["roc_auc"] <= 1.0
    assert result["confusion"]["tp"] + result["confusion"]["fn"] > 0
