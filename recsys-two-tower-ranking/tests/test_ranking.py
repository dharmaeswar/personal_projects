"""Tests for the ranking model."""

import numpy as np

from recsys.data import (build_history_features, generate_catalog,
                         generate_interactions, time_split)
from recsys.ranking import (Ranker, build_ranking_features, standardize)
from recsys.retrieval import TwoTowerModel


def _setup():
    df = generate_interactions(n_users=80, n_items=100, n_days=12)
    catalog = generate_catalog(n_items=100)
    # Features on the full log first, then split (see run_demo.py note).
    df = build_history_features(df)
    splits = time_split(df, train_days=8, val_days=2)
    train = splits["train"]
    val = splits["validation"]
    model = TwoTowerModel(n_users=80, n_items=100, dim=16)
    clicks = train[train["clicked"] == 1]
    model.fit(clicks["user_id"].to_numpy(), clicks["item_id"].to_numpy(),
              epochs=2, batch_size=128, lr=0.02)
    med = train.groupby("user_id")["price"].median()
    X_train = build_ranking_features(train, model, catalog, med)
    X_val = build_ranking_features(val, model, catalog, med)
    X_train, mean, std = standardize(X_train)
    X_val, _, _ = standardize(X_val, mean, std)
    return train, val, X_train, X_val


def test_feature_matrix_shape_and_names():
    train, _, X_train, _ = _setup()
    assert X_train.shape == (len(train), 6)
    assert np.isfinite(X_train).all()


def test_ranker_loss_decreases_and_proba_in_range():
    train, val, X_train, X_val = _setup()
    ranker = Ranker(n_features=6)
    losses = ranker.fit(X_train, train["clicked"].to_numpy(),
                        epochs=100, lr=0.05)
    assert losses[-1] < losses[0]
    probs = ranker.predict_proba(X_val)
    assert ((probs >= 0) & (probs <= 1)).all()
    # Predicted rate should be in the same ballpark as observed CTR.
    assert abs(probs.mean() - val["clicked"].mean()) < 0.15


def test_platt_calibration_improves_log_loss_and_mean():
    train, val, X_train, X_val = _setup()
    ranker = Ranker(n_features=6)
    ranker.fit(X_train, train["clicked"].to_numpy(), epochs=100, lr=0.05)
    y = val["clicked"].to_numpy(dtype=float)

    def log_loss(p):
        eps = 1e-12
        return float(-np.mean(y * np.log(p + eps)
                              + (1 - y) * np.log(1 - p + eps)))

    before = log_loss(ranker.predict_raw_proba(X_val))
    a, b = ranker.fit_calibration(X_val, y)
    after = log_loss(ranker.predict_proba(X_val))
    assert after <= before + 1e-9
    assert a > 0  # calibration must preserve the ranking direction
    # Mean predicted rate should now be close to the observed rate.
    assert abs(ranker.predict_proba(X_val).mean() - y.mean()) < 0.03
