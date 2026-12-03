"""Tests for mlops.tuning: features, boosted trees, CV, search, selection."""
import math

import pytest

from mlops.tuning import (
    FEATURE_ORDER,
    GradientBoostedTrees,
    accuracy_score,
    auc_score,
    build_features,
    cross_validate,
    features_to_matrix,
    grid_search,
    kfold_indices,
    select_model,
)

RAW = {
    "upvotes": 120, "downvotes": 30, "comments": 18, "shares": 6,
    "hours_since_post": 5.0, "author_post_count": 40,
    "community_members": 250000,
}


def test_build_features_values():
    feats = build_features(RAW)
    assert set(feats) == set(FEATURE_ORDER)
    assert feats["total_votes"] == 150
    assert feats["upvote_ratio"] == 0.8
    assert feats["controversy"] == pytest.approx(0.4)
    assert feats["engagement"] == 174
    assert feats["log_engagement"] == pytest.approx(math.log1p(174), abs=1e-3)
    assert feats["recency"] == pytest.approx(1 / 6, abs=1e-3)
    assert feats["comment_rate"] == pytest.approx(18 / 174, abs=1e-3)


def test_build_features_empty_event_is_safe():
    feats = build_features({})
    assert feats["total_votes"] == 0
    assert feats["upvote_ratio"] == 0.5
    assert feats["controversy"] == 0.0
    assert feats["recency"] == 1.0
    assert all(math.isfinite(v) for v in feats.values())


def test_features_to_matrix_fixed_order():
    rows = [build_features(RAW), build_features({})]
    matrix = features_to_matrix(rows)
    assert len(matrix) == 2
    assert all(len(r) == len(FEATURE_ORDER) for r in matrix)
    assert matrix[0][FEATURE_ORDER.index("total_votes")] == 150


def _separable_data(n=120, seed=7):
    rng = __import__("random").Random(seed)
    X, y = [], []
    for _ in range(n):
        x1, x2 = rng.gauss(0, 1), rng.gauss(0, 1)
        X.append([x1, x2])
        y.append(1 if x1 + 0.5 * x2 > 0.3 else 0)
    return X, y


def test_boosted_trees_learns_separable_data():
    X, y = _separable_data()
    model = GradientBoostedTrees(n_estimators=25, learning_rate=0.3)
    model.fit(X, y)
    assert auc_score(y, model.predict_proba(X)) >= 0.95
    assert accuracy_score(y, model.predict(X)) >= 0.90


def test_boosted_trees_probabilities_in_range():
    X, y = _separable_data()
    model = GradientBoostedTrees(n_estimators=5).fit(X, y)
    probs = model.predict_proba(X)
    assert all(0.0 <= p <= 1.0 for p in probs)
    assert model.predict(X) == [1 if p >= 0.5 else 0 for p in probs]


def test_boosted_trees_rejects_bad_params():
    with pytest.raises(ValueError):
        GradientBoostedTrees(n_estimators=0)
    with pytest.raises(ValueError):
        GradientBoostedTrees(learning_rate=0)
    with pytest.raises(ValueError):
        GradientBoostedTrees(min_samples_leaf=0)


def test_boosted_trees_rejects_mismatched_xy():
    with pytest.raises(ValueError):
        GradientBoostedTrees().fit([[1.0, 2.0]], [1, 0])


def test_auc_score_known_values():
    assert auc_score([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9]) == 1.0
    assert auc_score([0, 1], [0.9, 0.1]) == 0.0
    assert auc_score([0, 0, 1, 1], [0.4, 0.6, 0.5, 0.7]) == 0.75


def test_auc_score_needs_both_classes():
    with pytest.raises(ValueError):
        auc_score([1, 1, 1], [0.1, 0.2, 0.3])


def test_kfold_indices_cover_every_row_once():
    folds = kfold_indices(23, k=5, seed=3)
    assert len(folds) == 5
    flat = sorted(i for fold in folds for i in fold)
    assert flat == list(range(23))
    assert kfold_indices(20, k=5, seed=3) == kfold_indices(20, k=5, seed=3)


def test_kfold_rejects_bad_args():
    with pytest.raises(ValueError):
        kfold_indices(3, k=5)
    with pytest.raises(ValueError):
        kfold_indices(10, k=1)


def test_cross_validate_returns_sane_auc():
    X, y = _separable_data()
    result = cross_validate(
        lambda: GradientBoostedTrees(n_estimators=15), X, y, k=5)
    assert len(result["fold_aucs"]) == 5
    assert result["mean_auc"] >= 0.9
    assert all(0.0 <= a <= 1.0 for a in result["fold_aucs"])


def test_grid_search_ranks_best_first():
    X, y = _separable_data()
    ranked = grid_search([
        {"n_estimators": 2, "learning_rate": 0.3},
        {"n_estimators": 25, "learning_rate": 0.3},
    ], X, y, k=3)
    assert len(ranked) == 2
    assert ranked[0]["mean_auc"] >= ranked[1]["mean_auc"]
    assert ranked[0]["mean_auc"] >= 0.95
    assert {r["config"]["n_estimators"] for r in ranked} == {2, 25}


def test_select_model_promotes_when_holdout_clears_floor():
    ranked = [{"config": {"n_estimators": 25}, "mean_auc": 0.96,
               "fold_aucs": [0.95, 0.97]}]
    decision = select_model(ranked, [0.94])
    assert decision["decision"] == "promote"
    assert decision["selected"] == {"n_estimators": 25}


def test_select_model_rejects_low_holdout():
    ranked = [{"config": {"n_estimators": 25}, "mean_auc": 0.96,
               "fold_aucs": [0.95, 0.97]}]
    decision = select_model(ranked, [0.60])
    assert decision["decision"] == "reject"
    assert decision["selected"] is None
    assert "below floor" in decision["reason"]


def test_select_model_rejects_cv_holdout_gap():
    ranked = [{"config": {"n_estimators": 50}, "mean_auc": 0.99,
               "fold_aucs": [0.99, 0.99]}]
    decision = select_model(ranked, [0.75])
    assert decision["decision"] == "reject"
    assert "overfit" in decision["reason"]


def test_select_model_rejects_misaligned_inputs():
    with pytest.raises(ValueError):
        select_model([{"config": {}, "mean_auc": 0.9}], [0.9, 0.8])
