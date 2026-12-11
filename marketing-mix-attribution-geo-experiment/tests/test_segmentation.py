"""Tests for the Dec 11, 2026 segmentation + predictive-modeling module."""
import numpy as np

from mmm_geo.segmentation import (FEATURES, eda_summary, make_customers,
                                  predictive_models, run, segment_customers,
                                  transform_features)


def test_customers_seeded_and_shaped():
    a, b = make_customers(seed=42), make_customers(seed=42)
    assert len(a) == 4000 and a.equals(b)
    assert set(a["converted"].unique()) <= {0, 1}
    assert 0.05 < a["converted"].mean() < 0.60


def test_eda_summary():
    s = eda_summary(make_customers())
    assert s["n"] == 4000
    assert s["strongest_signal"] in FEATURES
    # Planted rule: recency gap hurts conversion, sessions help.
    assert s["point_biserial_corr"]["days_since_visit"] < 0
    assert s["point_biserial_corr"]["sessions"] > 0


def test_transform_standardises():
    Z = transform_features(make_customers())
    assert Z.shape == (4000, len(FEATURES))
    assert np.allclose(Z.mean(axis=0), 0, atol=1e-8)
    assert np.allclose(Z.std(axis=0), 1, atol=0.05)


def test_clustering_recovers_planted_segments():
    out = segment_customers(make_customers())
    assert len(out["profiles"]) == 4
    assert out["profiles"]["size"].sum() == 4000
    assert out["mean_purity"] > 0.55  # clusters track the planted segments
    rates = out["profiles"]["conversion_rate"]
    assert rates.max() > 2 * rates.min()  # segments differ in outcome


def test_predictive_models_beat_chance_on_held_out():
    m = predictive_models(make_customers())
    for auc in m["held_out_auc"].values():
        assert auc > 0.70
    # Stratified sampling keeps train/test conversion rates aligned.
    assert abs(m["train_rate"] - m["test_rate"]) < 0.02
    assert m["best_model"] in m["held_out_auc"]


def test_run_end_to_end():
    r = run()
    assert r["eda"]["n"] == 4000
    assert len(r["segmentation"]["profiles"]) == 4
    assert set(r["models"]["held_out_auc"]) == {
        "logistic_regression", "gradient_boosting"}
