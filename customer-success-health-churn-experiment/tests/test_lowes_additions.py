"""Tests for the Lowe's Customer Analytics addition (Dec 6, 2026):
k-means segmentation, decision-tree churn classifier, and OLS behaviour
drivers in customer_success.segmentation.
"""
from customer_success import data, propensity, segmentation


def _customers(n=600):
    return data.generate(n=n, seed=20261116)


def test_kmeans_assigns_every_customer_and_keeps_all_clusters_live():
    customers = _customers()
    rows = segmentation.feature_rows(customers)
    assignments, centroids, _, _ = segmentation.kmeans(rows, k=4)
    assert len(assignments) == len(customers)
    assert set(assignments) == {0, 1, 2, 3}
    assert len(centroids) == 4
    assert all(len(c) == len(segmentation.SEGMENT_FEATURES) for c in centroids)


def test_kmeans_is_deterministic_for_a_fixed_seed():
    customers = _customers()
    rows = segmentation.feature_rows(customers)
    a1, _, _, _ = segmentation.kmeans(rows, k=4)
    a2, _, _, _ = segmentation.kmeans(rows, k=4)
    assert a1 == a2


def test_kmeans_with_three_clusters():
    customers = _customers()
    rows = segmentation.feature_rows(customers)
    assignments, _, _, _ = segmentation.kmeans(rows, k=3)
    assert set(assignments) == {0, 1, 2}


def test_segment_profiles_cover_every_customer():
    customers = _customers()
    rows = segmentation.feature_rows(customers)
    assignments, _, _, _ = segmentation.kmeans(rows, k=4)
    profiles = segmentation.segment_profiles(customers, assignments, k=4)
    assert len(profiles) == 4
    assert sum(p["size"] for p in profiles) == len(customers)
    assert abs(sum(p["share"] for p in profiles) - 1.0) < 0.01
    for p in profiles:
        assert 0.0 <= p["retention_rate"] <= 1.0
        assert 0.0 <= p["churn_rate"] <= 1.0
        assert abs(p["retention_rate"] + p["churn_rate"] - 1.0) < 0.01
        assert 0.0 <= p["mean_nps"] <= 10.0


def test_segment_summary_names_follow_retention_rank():
    customers = _customers()
    rows = segmentation.feature_rows(customers)
    assignments, _, _, _ = segmentation.kmeans(rows, k=4)
    summary = segmentation.segment_summary(customers, assignments, k=4)
    assert len(summary) == 4
    names = [p["name"] for p in summary]
    assert names[0] in segmentation.SEGMENT_NAMES_BY_RETENTION
    assert len(set(names)) == 4  # one distinct name per live segment
    ranked = sorted(summary, key=lambda p: p["retention_rate"], reverse=True)
    assert ranked[0]["name"] == "Loyal core"
    assert ranked[-1]["name"] == "At-risk"


def test_decision_tree_respects_max_depth_and_beats_chance():
    customers = _customers()
    rows = segmentation.feature_rows(customers)
    labels = [0 if c["retained"] else 1 for c in customers]
    tr_rows, tr_y, te_rows, te_y = propensity.train_test_split(rows, labels)
    tree, importance = segmentation.fit_decision_tree(
        tr_rows, tr_y, list(segmentation.SEGMENT_FEATURES), max_depth=3
    )
    assert segmentation.tree_depth(tree) <= 3
    assert abs(sum(importance.values()) - 1.0) < 0.01
    assert all(v >= 0 for v in importance.values())
    probs = segmentation.tree_predict_proba(
        tree, te_rows, list(segmentation.SEGMENT_FEATURES)
    )
    preds = [1 if p >= 0.5 else 0 for p in probs]
    acc = sum(1 for y, p in zip(te_y, preds) if y == p) / len(te_y)
    assert acc > 0.60  # churn base rate is ~40%; the tree must beat chance


def test_decision_tree_top_driver_is_a_real_feature():
    customers = _customers()
    rows = segmentation.feature_rows(customers)
    labels = [0 if c["retained"] else 1 for c in customers]
    _, importance = segmentation.fit_decision_tree(
        rows, labels, list(segmentation.SEGMENT_FEATURES), max_depth=3
    )
    top = max(importance, key=importance.get)
    assert top in segmentation.SEGMENT_FEATURES
    assert importance[top] > 0


def test_ols_drivers_are_finite_and_ranked():
    customers = _customers()
    driver_features = [f for f in segmentation.SEGMENT_FEATURES if f != "nps"]
    rows = segmentation.feature_rows(customers, driver_features)
    target = [c["nps"] for c in customers]
    result = segmentation.fit_ols(rows, target, driver_features)
    assert 0.0 <= result["r_squared"] <= 1.0
    assert result["r_squared"] > 0.30  # NPS is planted on engagement, so fit is real
    assert set(result["coefficients"]) == set(driver_features)
    ranked = result["drivers_ranked"]
    assert len(ranked) == len(driver_features)
    assert all(abs(ranked[i][1]) >= abs(ranked[i + 1][1]) for i in range(len(ranked) - 1))
    assert ranked[0][0] in ("weekly_logins", "features_adopted", "tickets_90d")


def test_feature_rows_have_no_leakage_columns():
    customers = _customers()
    rows = segmentation.feature_rows(customers)
    assert len(rows) == len(customers)
    assert all(len(r) == len(segmentation.SEGMENT_FEATURES) for r in rows)
    assert "latent" not in segmentation.SEGMENT_FEATURES
    assert "churn_p" not in segmentation.SEGMENT_FEATURES
