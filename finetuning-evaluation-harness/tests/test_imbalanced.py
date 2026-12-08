import numpy as np

from finetune.imbalanced import (
    compare_operating,
    decile_capture,
    make_imbalanced_scores,
    operating_metrics,
    total_cost,
    tune_threshold,
)


def test_make_imbalanced_scores_shape_and_rate():
    y, base, tuned = make_imbalanced_scores(seed=0)
    assert len(y) == len(base) == len(tuned) == 5000
    assert 0.01 < float(np.mean(y)) < 0.03
    assert set(np.unique(y)) <= {0, 1}
    assert np.all((base >= 0) & (base <= 1))
    assert np.all((tuned >= 0) & (tuned <= 1))


def test_make_imbalanced_scores_deterministic():
    a = make_imbalanced_scores(seed=3)
    b = make_imbalanced_scores(seed=3)
    for x, z in zip(a, b):
        assert np.array_equal(x, z)


def test_operating_metrics_known_case():
    y = np.array([1, 1, 0, 0])
    scores = np.array([0.9, 0.4, 0.6, 0.1])
    m = operating_metrics(y, scores, threshold=0.5)
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (1, 1, 1, 1)
    assert m["precision"] == 0.5
    assert m["recall"] == 0.5
    assert m["f1"] == 0.5
    assert m["flagged"] == 2


def test_operating_metrics_no_flags():
    y = np.array([1, 0, 0])
    m = operating_metrics(y, np.array([0.1, 0.2, 0.3]), threshold=0.9)
    assert m["flagged"] == 0
    assert m["precision"] == 0.0
    assert m["recall"] == 0.0


def test_decile_capture_sums_to_one():
    y, _, tuned = make_imbalanced_scores(seed=0)
    rows = decile_capture(y, tuned)
    assert len(rows) == 10
    assert abs(sum(r["capture_share"] for r in rows) - 1.0) < 0.01
    assert rows[0]["fraud_rate"] >= rows[-1]["fraud_rate"]


def test_tuned_beats_base_on_recall_at_fixed_threshold():
    y, base, tuned = make_imbalanced_scores(seed=0)
    c = compare_operating(y, base, tuned, threshold=0.5)
    assert c["delta_recall"] > 0
    assert c["delta_f1"] > 0


def test_tune_threshold_minimizes_cost():
    y, _, tuned = make_imbalanced_scores(seed=0)
    best = tune_threshold(y, tuned)
    assert 0.05 <= best["threshold"] <= 0.95
    for t in (0.2, 0.5, 0.8):
        assert best["cost"] <= total_cost(y, tuned, t)


def test_total_cost_counts_fp_and_fn():
    y = np.array([1, 1, 0, 0])
    scores = np.array([0.9, 0.4, 0.6, 0.1])
    # At 0.5: 1 FP ($25) + 1 FN ($500) = $525.
    assert total_cost(y, scores, 0.5) == 525.0


def test_compare_operating_deltas_match_metrics():
    y, base, tuned = make_imbalanced_scores(seed=1)
    c = compare_operating(y, base, tuned, threshold=0.6)
    assert c["delta_recall"] == round(
        c["tuned"]["recall"] - c["base"]["recall"], 4)
    assert c["threshold"] == 0.6
