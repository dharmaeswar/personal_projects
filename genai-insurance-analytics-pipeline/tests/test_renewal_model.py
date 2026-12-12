"""Tests for the agency renewal-risk model (Applied Systems 2026-7996)."""
import pytest

from genai_pipeline.renewal_model import (
    FEATURES, LEAKAGE_FIELDS, Policy, calibration, choose_threshold,
    feature_matrix, forecast_renewals, make_book, mape, pr_auc,
    precision_recall, roc_auc, run_renewal_model, time_split,
)


def test_book_is_seeded_and_imbalanced():
    book = make_book()
    assert len(book) == 2400
    rate = sum(p.renewed for p in book) / len(book)
    assert 0.65 < rate < 0.92            # minority class = non-renewals
    assert [p.renewed for p in make_book()[:20]] == [p.renewed for p in book[:20]]


def test_leakage_fields_refused():
    bad = Policy("PX", 0, {**{f: 0 for f in FEATURES},
                           "post_renewal_premium": 100}, 1)
    with pytest.raises(ValueError):
        feature_matrix([bad])
    assert set(LEAKAGE_FIELDS) & set(FEATURES) == set()


def test_time_split_never_trains_on_future():
    train, test = time_split(make_book())
    assert max(p.scored_month for p in train) < min(p.scored_month for p in test)
    assert len(train) + len(test) == 2400


def test_auc_metrics_on_perfect_and_random_scores():
    y = [0, 0, 1, 1]
    assert roc_auc(y, [0.1, 0.2, 0.8, 0.9]) == 1.0
    assert pr_auc(y, [0.1, 0.2, 0.8, 0.9]) == 1.0
    assert roc_auc(y, [0.5, 0.5, 0.5, 0.5]) == 0.5


def test_threshold_honours_recall_floor():
    y = [1] * 80 + [0] * 20
    scores = [0.9] * 70 + [0.4] * 10 + [0.3] * 20
    t = choose_threshold(y, scores, min_recall=0.80)
    _, recall = precision_recall(y, scores, t)
    assert recall >= 0.80


def test_calibration_bins_cover_test_set():
    result = run_renewal_model()
    assert sum(n for _, _, n in result["calibration"]) == result["test"]
    for predicted, observed, _ in result["calibration"]:
        assert 0 <= predicted <= 1 and 0 <= observed <= 1


def test_model_beats_chance_on_holdout():
    result = run_renewal_model()
    assert result["roc_auc"] > 0.65
    assert result["pr_auc"] > result["renewal_rate"]
    assert result["recall_at_threshold"] >= 0.80
    assert result["top_drivers"][0][0] in FEATURES


def test_forecast_shape_and_mape():
    monthly = [100.0 + 2 * i for i in range(24)]
    fc = forecast_renewals(monthly[:21], horizon=3)
    assert len(fc) == 3 and all(v > 0 for v in fc)
    assert mape([100.0, 200.0], [110.0, 180.0]) == pytest.approx(0.1)
