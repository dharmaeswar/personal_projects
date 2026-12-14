"""Tests for the Pro Intelligence layer added Dec 14, 2026 (Req200350)."""
import pytest

from retail_platform.pro_intelligence import (
    RepeatBuyerClassifier,
    customer_features,
    forecast_monthly_sales,
    generate_pro_data,
    load_sqlite,
    monthly_kpis,
    rep_action_queue,
    rep_scorecard,
    reconcile_sales,
    seeded_demo,
    segment_kpis,
    tableau_dashboard_spec,
    validate_orders,
)


@pytest.fixture(scope="module")
def data():
    return generate_pro_data()


@pytest.fixture(scope="module")
def valid(data):
    return validate_orders(data)[0]


@pytest.fixture(scope="module")
def conn(data, valid):
    return load_sqlite(data, valid)


def test_generation_is_deterministic_and_sized(data):
    again = generate_pro_data()
    assert again == data
    assert len(data["customers"]) == 240
    assert len(data["reps"]) == 24
    assert {o["month"] for o in data["orders"]} == set(range(1, 13))


def test_validation_quarantines_each_planted_defect(data):
    valid_rows, quarantined = validate_orders(data)
    assert len(quarantined) == 3
    assert {q["reason"] for q in quarantined} == {
        "duplicate_order_id", "non_positive_amount", "orphan_customer"}
    assert all(o["amount"] > 0 for o in valid_rows)
    assert len({o["order_id"] for o in valid_rows}) == len(valid_rows)


def test_monthly_kpis_cover_twelve_months_with_growth(conn):
    monthly = monthly_kpis(conn)
    assert [r["month"] for r in monthly] == list(range(1, 13))
    assert monthly[0]["sales_growth_pct"] is None
    assert all(r["sales"] > 0 and r["active_customers"] > 0 for r in monthly)
    assert all(r["sales_growth_pct"] is not None for r in monthly[1:])


def test_segment_kpis_sum_to_total_sales(conn, valid):
    segments = segment_kpis(conn)
    assert len(segments) == 4
    assert sum(s["customers"] for s in segments) == 240
    total = round(sum(o["amount"] for o in valid), 2)
    assert sum(s["sales"] for s in segments) == pytest.approx(total, abs=0.05)
    assert segments == sorted(segments, key=lambda s: s["sales"], reverse=True)


def test_rep_scorecard_is_ranked_and_capped(conn):
    card = rep_scorecard(conn, limit=5)
    assert len(card) == 5
    assert card == sorted(card, key=lambda r: r["sales"], reverse=True)
    assert all(r["avg_ticket"] > 0 for r in card)


def test_sql_and_python_totals_reconcile(conn, valid):
    result = reconcile_sales(conn, valid)
    assert result["match"] is True
    assert result["sql_total"] == result["python_total"]


def test_dashboard_spec_has_fields_sheets_and_rows(conn):
    spec = tableau_dashboard_spec(monthly_kpis(conn), segment_kpis(conn))
    assert spec["workbook"] == "Pro Intelligence Sales Dashboard"
    assert set(spec["calculated_fields"]) == {
        "Sales Growth %", "Avg Ticket", "Sales per Customer"}
    assert len(spec["sheets"]) == 4
    assert len(spec["monthly_rows"]) == 12
    with pytest.raises(ValueError):
        tableau_dashboard_spec([], [])


def test_forecast_holdout_is_scored_against_naive(conn):
    result = forecast_monthly_sales(monthly_kpis(conn), holdout_months=3)
    assert result["holdout_months"] == 3
    assert result["mae"] >= 0 and result["naive_mae"] >= 0
    assert result["next_month_forecast"] > 0
    with pytest.raises(ValueError):
        forecast_monthly_sales(monthly_kpis(conn)[:5])


def test_customer_features_have_no_label_leakage(data, valid):
    rows = customer_features(data, valid, through_month=9)
    assert len(rows) == 240
    assert all(r["last_month_early"] <= 9 for r in rows)
    assert {r["repeat_buyer"] for r in rows} <= {0, 1}
    early_orders = sum(1 for o in valid if o["month"] <= 9)
    assert sum(r["orders_early"] for r in rows) == early_orders


def test_classifier_learns_repeat_signal(data, valid):
    rows = customer_features(data, valid)
    train = [r for i, r in enumerate(rows) if i % 4 != 0]
    test = [r for i, r in enumerate(rows) if i % 4 == 0]
    clf = RepeatBuyerClassifier().fit(train)
    score = clf.score(test)
    assert score["customers"] == 60
    assert score["auc"] > 0.55
    assert 0.0 <= score["accuracy"] <= 1.0
    probs = clf.predict_proba(test)
    assert all(0.0 <= p <= 1.0 for p in probs)
    with pytest.raises(ValueError):
        RepeatBuyerClassifier().fit(rows[:5])


def test_action_queue_respects_rep_capacity(data, valid):
    rows = customer_features(data, valid)
    clf = RepeatBuyerClassifier().fit(rows)
    queue = rep_action_queue(rows, clf.predict_proba(rows),
                             capacity_per_rep=3)
    per_rep = {}
    for item in queue:
        per_rep[item["rep_id"]] = per_rep.get(item["rep_id"], 0) + 1
    assert max(per_rep.values()) <= 3
    assert all(item["expected_value"] >= 0 for item in queue)
    with pytest.raises(ValueError):
        rep_action_queue(rows, [0.5])
    with pytest.raises(ValueError):
        rep_action_queue(rows, clf.predict_proba(rows), capacity_per_rep=0)


def test_seeded_demo_end_to_end():
    demo = seeded_demo()
    assert demo["customers"] == 240 and demo["reps"] == 24
    assert demo["quarantined"] == 3
    assert demo["reconciliation"]["match"] is True
    assert demo["months"] == 12
    assert demo["classifier"]["auc"] > 0.55
    assert demo["action_queue_size"] > 0
    assert demo["top_action"]["expected_value"] >= 0
