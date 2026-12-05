from genai_pipeline import analytics


def test_marts_reconcile(db_path, mart_rows):
    result = analytics.build_marts(db_path)
    assert result["checks"]["claims_row_count_reconciles"] is True
    assert result["checks"]["claims_amount_reconciles"] is True
    assert result["checks"]["all_claims_have_policy"] is True
    assert len(mart_rows) == 180


def test_loss_ratio_by_product(db_path):
    result = analytics.build_marts(db_path)
    products = {r["product"] for r in result["loss_ratio"]}
    assert products == {"STD", "LTD", "Life"}
    for row in result["loss_ratio"]:
        assert row["claims_filed"] == 60
        assert 0 < row["loss_ratio"] < 2


def test_ols_fit_known_line():
    fit = analytics.ols_fit([1, 2, 3, 4], [2, 4, 6, 8])
    assert fit["slope"] == 2.0
    assert fit["intercept"] == 0.0
    assert fit["r2"] == 1.0


def test_feature_ranking_sorted(mart_rows):
    ranked = analytics.rank_features(mart_rows)
    assert [r["feature"] for r in ranked] == ["amount", "lives_covered",
                                              "premium_monthly"] or \
        all(abs(ranked[i]["correlation_with_duration"]) >=
            abs(ranked[i + 1]["correlation_with_duration"])
            for i in range(len(ranked) - 1))
    assert len(ranked) == 3


def test_kmeans_cluster_sizes_sum(mart_rows):
    points = [(r["amount"], r["duration_days"]) for r in mart_rows]
    result = analytics.kmeans(points, k=3)
    assert sum(result["cluster_sizes"]) == len(points)
    assert len(result["centroids"]) == 3


def test_analyze_summary(db_path):
    result = analytics.analyze(db_path)
    assert result["row_count"] == 180
    assert 0 < result["approval_rate"] < 1
    assert -1 <= result["duration_regression_on_amount"]["r2"] <= 1
    assert all(result["reconciliation"].values())
