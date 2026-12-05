"""Tests for the serving layer: scores, statuses, and metrics."""

from prepayment_serving.api import PrepaymentServingApi

LOAN = {
    "loan_id": "LN-1", "wac": 7.5, "current_rate": 6.0,
    "loan_age_months": 36, "remaining_term_months": 324,
    "ltv": 0.80, "fico": 720, "balance": 400000.0,
}


def test_serve_scores_champion_by_default():
    api = PrepaymentServingApi()
    status, payload = api.serve(dict(LOAN))
    assert status == 200
    assert payload["model_version"] == "v2"
    assert payload["cpr"] == 0.075239
    assert payload["smm"] == 0.006497
    assert payload["monthly_prepayment"] == 2598.86


def test_serve_v1_challenger_matches_psa():
    api = PrepaymentServingApi()
    status, payload = api.serve(dict(LOAN, model_version="v1"))
    assert status == 200
    assert payload["cpr"] == 0.06
    assert payload["monthly_prepayment"] == 2057.21


def test_serve_invalid_request_returns_422_with_details():
    api = PrepaymentServingApi()
    status, payload = api.serve(dict(LOAN, fico=200))
    assert status == 422
    assert payload["details"]["fico"] == "below minimum 300"


def test_serve_unknown_version_returns_400():
    api = PrepaymentServingApi()
    status, payload = api.serve(dict(LOAN, model_version="v9"))
    assert status == 400
    assert "unknown model version" in payload["error"]


def test_health_lists_models_champion_first():
    api = PrepaymentServingApi()
    health = api.health()
    assert health["status"] == "UP"
    assert health["models"] == ["v2", "v1"]
    assert health["champion"] == "v2"


def test_metrics_count_requests_and_errors():
    api = PrepaymentServingApi()
    api.serve(dict(LOAN))
    api.serve(dict(LOAN, fico=200))
    summary = {m["version"]: m for m in api.metrics_summary()["models"]}
    assert summary["v2"]["requests"] == 2
    assert summary["v2"]["errors"] == 1
    assert summary["v2"]["p50_ms"] is not None
