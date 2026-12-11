"""Tests for wealth analytics (client_analytics/wealth_analytics.py)."""

from client_analytics import wealth_analytics as wa


def test_book_is_seeded_and_sized():
    c1, m1 = wa.build_wealth_book()
    c2, m2 = wa.build_wealth_book()
    assert c1 == c2 and m1 == m2
    assert len(c1) == 240
    assert len(m1) == 240 * 4 * 5
    assert all(abs(m["net_flow"] - (m["inflow"] - m["outflow"])) < 0.01 for m in m1)


def test_segmentation_rules():
    assert wa.segment_client({"assets": 20_000_000, "engagement": 0.1}) == "Ultra High Net Worth"
    assert wa.segment_client({"assets": 2_000_000, "engagement": 0.9}) == "High Net Worth"
    assert wa.segment_client({"assets": 2_000_000, "engagement": 0.1}) == "Affluent"
    assert wa.segment_client({"assets": 500_000, "engagement": 0.9}) == "Affluent"
    assert wa.segment_client({"assets": 50_000, "engagement": 0.9}) == "Emerging Affluent"


def test_segmentation_summary_sums_to_book():
    clients, _ = wa.build_wealth_book()
    summary = wa.segmentation_summary(clients)
    assert sum(r["clients"] for r in summary) == 240
    assert abs(sum(r["asset_share_pct"] for r in summary) - 100.0) < 0.1


def test_money_movements_cover_all_products():
    _, movements = wa.build_wealth_book()
    rows = wa.money_movements(movements)
    assert [r["product"] for r in rows] == list(wa.PRODUCTS)
    for r in rows:
        assert abs(r["net_flow"] - (r["inflow"] - r["outflow"])) < 0.05


def test_sql_cross_check_matches_python():
    clients, movements = wa.build_wealth_book()
    check = wa.sql_cross_check(clients, movements)
    assert check["mismatches"] == []
    assert sum(check["sql_segment_counts"].values()) == 240


def test_welch_t_detects_planted_difference():
    out = wa.welch_t([10, 11, 12, 13, 14], [1, 2, 3, 4, 5])
    assert out["t"] > 5 and out["cohens_d"] > 3
    assert wa.welch_t([1], [2, 3])["t"] is None


def test_diff_in_diff_recovers_synthetic_lift_direction():
    clients, movements = wa.build_wealth_book()
    out = wa.diff_in_diff(clients, movements)
    assert out["treated_change"] > out["control_change"]
    assert out["did_estimate"] > 0


def test_vif_flags_collinear_feature():
    base = [float(i) for i in range(1, 41)]
    feats = {"a": base, "b": [2 * x for x in base],
             "c": [float((i * 7) % 13) for i in range(40)]}
    out = wa.vif(feats)
    assert out["a"] > 10 or out["a"] == float("inf")
    assert out["c"] < out["a"]


def test_ridge_recovers_coefficients():
    X = [[float(i), float(i % 3)] for i in range(30)]
    y = [5 + 2 * row[0] - 1 * row[1] for row in X]
    beta = wa.ridge_regression(X, y, lam=0.001)
    assert abs(beta[0] - 5) < 0.1
    assert abs(beta[1] - 2) < 0.1
    assert abs(beta[2] + 1) < 0.1


def test_lookalike_scores_sorted_and_bounded():
    clients, _ = wa.build_wealth_book()
    scores = wa.lookalike_scores(clients)
    assert len(scores) == 240
    assert scores[0]["lookalike_score"] >= scores[-1]["lookalike_score"]
    assert all(0 <= s["lookalike_score"] <= 1.0 for s in scores)


def test_ai_use_cases_ranked_by_value_over_cost():
    ranked = wa.rank_ai_use_cases()
    assert ranked[0]["priority_score"] >= ranked[-1]["priority_score"]
    assert ranked[0]["name"] == "Money-movement anomaly alerts"


def test_run_wealth_analytics_end_to_end():
    out = wa.run_wealth_analytics()
    assert out["clients"] == 240 and out["movement_rows"] == 4800
    assert out["sql_cross_check"]["mismatches"] == []
    assert set(out["vif"]) == {"log_assets", "engagement", "tenure_years", "digital_share"}
    assert len(out["top_lookalikes"]) == 5
