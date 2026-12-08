import numpy as np
import pandas as pd
import pytest

from insurance_loss_cost import data as data_mod
from insurance_loss_cost import diagnostics, features, models


@pytest.fixture(scope="module")
def prepared():
    frame = data_mod.generate_policies(n_policies=2000, seed=42)
    train, test = features.split_by_year(frame, test_year=2025)
    cols = features.feature_columns(train)
    return {
        "train": train,
        "test": test,
        "cols": cols,
        "X_train": features.align_features(train, cols),
        "X_test": features.align_features(test, cols),
        "y_train": train[features.TARGET],
        "y_test": test[features.TARGET],
    }


def test_all_loss_cost_models_fit_and_predict_non_negative(prepared):
    for model in models.loss_cost_models():
        model.fit(prepared["X_train"], prepared["y_train"])
        preds = model.predict(prepared["X_test"])
        assert len(preds) == len(prepared["y_test"])
        assert np.isfinite(preds).all()
        assert (preds >= 0).all()


def test_tree_models_rank_better_than_chance(prepared):
    # Loss cost is dominated by rare, high-variance claims, so RMSE is a
    # weak discriminator on one test year; ranking power (Gini) is the
    # honest check that the trees learned the rating factors.
    y_test = prepared["y_test"]
    for model in [models.RandomForestLossCost(), models.GradientBoostingLossCost()]:
        model.fit(prepared["X_train"], prepared["y_train"])
        preds = model.predict(prepared["X_test"])
        assert diagnostics.gini_coefficient(y_test, preds) > 0.05
        assert diagnostics.lift_top_decile(y_test, preds) > 1.0


def test_glm_frequency_and_severity(prepared):
    train, test = prepared["train"], prepared["test"]
    freq = models.GLMFrequency()
    freq.fit(prepared["X_train"], train["claim_count"], exposure=train["exposure"])
    freq_preds = freq.predict(prepared["X_test"])
    assert np.isfinite(freq_preds).all() and (freq_preds >= 0).all()

    claimed = train["claim_count"] > 0
    sev = models.GLMSeverity()
    sev.fit(prepared["X_train"][claimed], train.loc[claimed, "avg_severity"])
    test_claimed = test["claim_count"] > 0
    sev_preds = sev.predict(prepared["X_test"][test_claimed])
    assert np.isfinite(sev_preds).all() and (sev_preds >= 0).all()
    assert len(sev_preds) == int(test_claimed.sum())


def test_risk_segments_cover_all_policies(prepared):
    segments = models.RiskSegments(n_clusters=4)
    segments.fit(prepared["X_train"], prepared["y_train"])
    table = segments.segment_table_
    assert table is not None
    assert len(table) == 4
    assert int(table["policies"].sum()) == len(prepared["y_train"])
    labels = segments.predict(prepared["X_test"])
    assert set(np.unique(labels)) <= {0, 1, 2, 3}
    assert len(labels) == len(prepared["y_test"])


def test_loss_cost_models_returns_four(prepared):
    assert [m.name for m in models.loss_cost_models()] == [
        "tweedie-glm",
        "random-forest",
        "hist-gradient-boosting",
        "mlp-neural-net",
    ]
