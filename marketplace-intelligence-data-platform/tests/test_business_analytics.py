"""Tests for the Business Analytics module.

Every expected number comes from the seeded weekly rows in
``marketintel.business_analytics.seed_weekly_rows`` — totals are
hand-checkable sums of the seeded table, so a wrong formula fails.
"""

from marketintel.business_analytics import (
    METRICS,
    answer_question,
    business_analytics_report,
    category_breakdown,
    compute_metrics,
    dashboards,
    decompose_revenue_change,
    forecast_revenue,
    seed_weekly_rows,
)


def test_seed_has_twelve_weeks_in_order():
    rows = seed_weekly_rows()
    assert len(rows) == 12
    assert [r.week for r in rows] == list(range(1, 13))
    assert all(r.requests > 0 and r.contacts > 0 and r.hires > 0 for r in rows)
    assert all(r.contacts <= r.requests and r.hires <= r.contacts for r in rows)


def test_compute_metrics_totals_and_rates():
    rows = seed_weekly_rows()
    m = compute_metrics(rows)
    assert m["requests"] == 14610
    assert m["contacts"] == 8067
    assert m["hires"] == 2836
    assert m["revenue_usd"] == 191430.0
    assert m["gmv_usd"] == 1191120.0
    assert m["contact_rate"] == 0.5522
    assert m["hire_rate"] == 0.3516
    assert m["overall_conversion"] == 0.1941
    assert m["revenue_per_request"] == 13.1027
    assert m["take_rate"] == 0.1607


def test_compute_metrics_empty_input_returns_zeros():
    m = compute_metrics([])
    assert m["requests"] == 0
    assert m["contact_rate"] == 0.0
    assert m["take_rate"] == 0.0


def test_every_metric_has_one_governed_definition():
    assert set(METRICS) >= {
        "requests",
        "contact_rate",
        "hire_rate",
        "overall_conversion",
        "revenue_per_request",
        "take_rate",
        "revenue_usd",
    }
    for name, definition in METRICS.items():
        assert definition.name == name
        assert definition.formula
        assert definition.owner


def test_revenue_decomposition_sums_exactly():
    rows = seed_weekly_rows()
    d = decompose_revenue_change(rows[:6], rows[6:])
    assert d["revenue_a"] == 85725.0
    assert d["revenue_b"] == 105705.0
    assert d["revenue_change"] == 19980.0
    assert d["volume_effect"] + d["value_effect"] == d["revenue_change"]
    # Seeded revenue per hire is 67.50 in both halves, so the whole
    # move is volume: more hires, same value per hire.
    assert d["revenue_per_hire_a"] == 67.5
    assert d["revenue_per_hire_b"] == 67.5
    assert d["value_effect"] == 0.0
    assert d["driver"] == "volume"


def test_category_breakdown_shares_sum_to_one():
    rows = seed_weekly_rows()
    b = category_breakdown(rows)
    assert b["total_revenue"] == 191430.0
    assert abs(sum(b["share"].values()) - 1.0) < 0.001
    assert b["largest"] == "Plumbing"
    assert b["share"]["Plumbing"] == 0.3855


def test_forecast_holdout_mape_is_small_and_forecast_grows():
    rows = seed_weekly_rows()
    f = forecast_revenue(rows)
    assert f["train_weeks"] == 8
    assert f["holdout_weeks"] == 4
    assert f["holdout_mape"] == 0.02
    assert f["slope_per_week"] == 547.55
    assert [w["week"] for w in f["forecast"]] == [13, 14, 15, 16]
    assert f["forecast"][0]["forecast_revenue_usd"] == 19511.59
    values = [w["forecast_revenue_usd"] for w in f["forecast"]]
    assert values == sorted(values)


def test_forecast_recovers_exact_linear_series():
    # A perfectly linear series must be recovered exactly by the fit.
    from marketintel.business_analytics import WeeklyRow

    rows = [
        WeeklyRow(week=w, requests=100, contacts=50, hires=20,
                  revenue_usd=1000.0 + 100.0 * w, gmv_usd=6000.0)
        for w in range(1, 13)
    ]
    f = forecast_revenue(rows)
    assert f["holdout_mape"] == 0.0
    assert f["forecast"][0]["forecast_revenue_usd"] == 2300.0


def test_dashboards_cover_the_key_metrics():
    names = {d["name"] for d in dashboards()}
    assert names == {"Executive Summary", "Marketplace Health", "Revenue Forecast"}
    all_metrics = {m for d in dashboards() for m in d["metrics"]}
    assert {"requests", "contact_rate", "hire_rate", "overall_conversion",
            "revenue_usd", "revenue_per_request", "take_rate"} <= all_metrics
    assert all(d["owner"] and d["cadence"] and d["audience"] for d in dashboards())


def test_self_serve_answers_known_questions():
    rows = seed_weekly_rows()
    ans = answer_question("What is our contact rate?", rows)
    assert ans["metric"] == "contact_rate"
    assert ans["value"] == 0.5522
    assert ans["definition"] == "contacts / requests"
    assert ans["queued_for_review"] is False
    assert "0.5522" in ans["answer"]
    assert answer_question("What is the revenue forecast?", rows)["metric"] == "revenue_usd"
    assert answer_question("How many hires did we get?", rows)["metric"] == "hires"


def test_self_serve_queues_unknown_questions_for_review():
    rows = seed_weekly_rows()
    ans = answer_question("How is the weather in Buffalo?", rows)
    assert ans["queued_for_review"] is True
    assert ans["metric"] is None
    assert ans["value"] is None
    assert ans["answer"] is None


def test_one_call_report_holds_every_piece():
    report = business_analytics_report()
    assert report["weeks"] == 12
    assert report["metrics"]["requests"] == 14610
    assert report["revenue_deep_dive"]["revenue_change"] == 19980.0
    assert report["category_breakdown"]["largest"] == "Plumbing"
    assert report["forecast"]["holdout_mape"] == 0.02
    assert len(report["dashboards"]) == 3
    assert len(report["self_serve_examples"]) == 3
    assert all(not e["queued_for_review"] for e in report["self_serve_examples"])
