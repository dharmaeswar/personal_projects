from customer_success.decision_science import (
    correlation, decision_report, driver_model, forecast_binds,
    generate_partner_months, monitor, quality_checks, segment_partners,
)


def test_seeded_data_is_complete_and_valid():
    rows = generate_partner_months()
    assert quality_checks(rows) == {
        "rows": 96, "partners": 4, "months": 24,
        "invalid_funnels": 0, "missing_or_negative": 0, "complete": True,
    }


def test_generation_is_deterministic():
    assert generate_partner_months() == generate_partner_months()


def test_correlation_bounds_and_identity():
    assert correlation([1, 2, 3], [1, 2, 3]) == 1.0
    assert -1 <= correlation([1, 2, 3], [3, 1, 2]) <= 1


def test_driver_model_has_all_drivers():
    model = driver_model(generate_partner_months())
    assert set(model["coefficients"]) == {
        "intercept", "quote_rate", "digital_share", "prior_claims_rate", "spend_per_lead"}
    assert model["mae"] < 0.05


def test_segments_ranked_by_premium_per_lead():
    segments = segment_partners(generate_partner_months())
    values = [s["premium_per_lead"] for s in segments]
    assert values == sorted(values, reverse=True)
    assert all(s["segment"] in {"Grow", "Optimize", "Fix"} for s in segments)


def test_forecast_shape_and_holdout():
    result = forecast_binds(generate_partner_months())
    assert len(result["history"]) == 24
    assert len(result["forecast"]) == 3
    assert all(v > 0 for v in result["forecast"])
    assert result["holdout_mae"] > 0


def test_monitoring_rates_are_valid():
    result = monitor(generate_partner_months())
    assert 0 < result["baseline_bind_rate"] < 1
    assert 0 < result["recent_bind_rate"] < 1
    assert isinstance(result["alert"], bool)


def test_report_recommendation_names_best_and_weakest():
    report = decision_report()
    assert report["segments"][0]["partner"] in report["recommendation"]
    assert report["segments"][-1]["partner"] in report["recommendation"]
