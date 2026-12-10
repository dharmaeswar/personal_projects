"""Tests for the ML layer added Dec 10, 2026 (Home Depot Req200423)."""
import pytest

from retail_platform.ml_models import (
    DailyRevenueForecaster,
    KMeansSegmenter,
    detect_anomalies,
    predict_endpoint,
    seeded_demo,
)


def _series(days=120):
    return [(d % 7, 1000.0 + 5.0 * d + (300.0 if d % 7 >= 5 else 0.0))
            for d in range(days)]


def test_forecaster_recovers_trend_and_seasonality():
    f = DailyRevenueForecaster().fit(_series())
    assert f.slope == pytest.approx(5.0, abs=0.5)
    assert f.seasonal[5] > f.seasonal[1]  # weekend lift recovered


def test_forecaster_holdout_beats_naive_on_trending_series():
    s = _series(150)
    result = DailyRevenueForecaster().score_holdout(s[:120], s[120:])
    assert result["holdout_days"] == 30
    assert result["beats_naive"] is True
    assert result["mae"] < result["naive_mae"]


def test_forecaster_rejects_short_series_and_bad_horizon():
    with pytest.raises(ValueError):
        DailyRevenueForecaster().fit(_series(10))
    f = DailyRevenueForecaster().fit(_series())
    with pytest.raises(ValueError):
        f.predict(0, 0)


def test_kmeans_is_deterministic_and_sizes_sum_to_n():
    rows = [[float(i % 10), float(i * 7 % 500)] for i in range(90)]
    a = KMeansSegmenter(k=3, seed=42).fit(rows)
    b = KMeansSegmenter(k=3, seed=42).fit(rows)
    assert a.labels_ == b.labels_
    assert sum(a.segment_sizes().values()) == 90
    assert a.inertia_ > 0


def test_kmeans_predict_matches_training_label_for_centroid_row():
    rows = [[0.0, 0.0]] * 10 + [[100.0, 100.0]] * 10
    seg = KMeansSegmenter(k=2, seed=1).fit(rows)
    assert seg.predict([0.0, 0.0]) != seg.predict([100.0, 100.0])
    with pytest.raises(ValueError):
        KMeansSegmenter(k=5).fit([[1.0, 2.0]])


def test_anomaly_detection_flags_planted_spike_only():
    values = [100.0] * 50 + [1000.0]
    found = detect_anomalies(values, z_threshold=3.0)
    assert [f["index"] for f in found] == [50]
    assert detect_anomalies([5.0, 5.0, 5.0]) == []
    assert detect_anomalies([1.0, 2.0]) == []


def test_predict_endpoint_shape_and_validation():
    out = predict_endpoint({
        "model": {"slope": 5.0, "intercept": 1000.0, "seasonal": {"5": 300.0}},
        "instances": [{"weekday": 5, "day_index": 10},
                      {"weekday": 1, "day_index": 10}],
    })
    assert out == {"predictions": [1350.0, 1050.0]}
    with pytest.raises(ValueError):
        predict_endpoint({"model": {}, "instances": [{"weekday": 9, "day_index": 0}]})


def test_seeded_demo_end_to_end():
    demo = seeded_demo()
    assert demo["days"] == 180 and demo["customers"] == 400
    assert sum(demo["segment_sizes"].values()) == 400
    assert 60 in demo["anomaly_indexes"]  # planted 3x spike is caught
    assert demo["forecast"]["holdout_days"] == 30
