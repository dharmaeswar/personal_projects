import pytest

from eval_platform.classification import (
    average_precision,
    best_threshold,
    confusion_at_threshold,
    precision_recall_curve,
    score_anomaly_events,
    slice_metrics,
)

LABELS = [1, 1, 1, 0, 0, 0, 0]
SCORES = [0.9, 0.8, 0.4, 0.7, 0.3, 0.2, 0.1]


def test_confusion_counts_and_metrics():
    c = confusion_at_threshold(LABELS, SCORES, 0.5)
    assert (c.tp, c.fp, c.fn, c.tn) == (2, 1, 1, 3)
    assert c.precision == pytest.approx(2 / 3)
    assert c.recall == pytest.approx(2 / 3)
    assert c.specificity == pytest.approx(0.75)
    assert c.f1 == pytest.approx(2 / 3)
    assert c.support == 3


def test_confusion_zero_denominators():
    c = confusion_at_threshold([0, 0], [0.1, 0.2], 0.5)
    assert c.precision == 0.0 and c.recall == 0.0 and c.f1 == 0.0


def test_precision_recall_curve_monotone_recall():
    points = precision_recall_curve(LABELS, SCORES)
    recalls = [r for _t, _p, r in points]
    assert recalls == sorted(recalls)
    assert points[-1][2] == pytest.approx(1.0)


def test_average_precision_perfect_and_imperfect():
    assert average_precision([1, 1, 0, 0], [0.9, 0.8, 0.2, 0.1]) == pytest.approx(1.0)
    ap = average_precision(LABELS, SCORES)
    assert 0.0 < ap < 1.0


def test_best_threshold_respects_precision_floor():
    threshold, c = best_threshold(LABELS, SCORES, min_precision=0.9)
    assert c.precision >= 0.9
    assert threshold == pytest.approx(0.8)
    with pytest.raises(ValueError):
        best_threshold([0, 1], [0.9, 0.1], min_precision=1.0)


def test_slice_metrics_per_group():
    out = slice_metrics(LABELS, SCORES,
                        ["hw", "hw", "city", "hw", "city", "city", "hw"], 0.5)
    assert out["hw"].tp == 2 and out["hw"].fp == 1
    assert out["city"].fn == 1 and out["city"].tn == 2


def test_anomaly_event_scoring_with_tolerance():
    score = score_anomaly_events([10.0, 50.0, 90.0], [11.0, 48.0, 30.0], 3.0)
    assert (score.matched, score.false_alarms, score.missed) == (2, 1, 1)
    assert score.precision == pytest.approx(2 / 3)
    assert score.recall == pytest.approx(2 / 3)


def test_anomaly_event_no_double_match():
    score = score_anomaly_events([10.0], [9.5, 10.5], 1.0)
    assert (score.matched, score.false_alarms, score.missed) == (1, 1, 0)


def test_input_validation():
    with pytest.raises(ValueError):
        confusion_at_threshold([1], [0.5, 0.6], 0.5)
    with pytest.raises(ValueError):
        confusion_at_threshold([], [], 0.5)
    with pytest.raises(ValueError):
        confusion_at_threshold([2], [0.5], 0.5)
    with pytest.raises(ValueError):
        score_anomaly_events([1.0], [1.0], -1.0)
