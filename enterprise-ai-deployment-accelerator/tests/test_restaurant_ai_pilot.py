import pytest
from enterprise_ai_deployment.restaurant_ai_pilot import *

def test_validate_accepts_seeded_orders():
    valid, rejected = validate_orders(seeded_orders())
    assert len(valid) == 14 and rejected == []

def test_validate_rejects_bad_rows_with_reasons():
    valid, rejected = validate_orders([Order("", -1, -2, 0, "phone")])
    assert valid == [] and len(rejected[0][1]) == 5

def test_features_group_by_store():
    rows = feature_rows(seeded_orders())
    assert [r["store_id"] for r in rows] == ["DET-01", "DET-02"]
    assert rows[0]["days"] == 7 and rows[0]["last_units"] == 124

def test_forecast_uses_recent_trend():
    assert forecast_units(seeded_orders(), "DET-01") == 124

def test_forecast_requires_history():
    with pytest.raises(ValueError):
        forecast_units(seeded_orders()[:2], "DET-01")

def test_gate_ready_when_all_checks_pass():
    result = pilot_gate({"valid_share": .99, "mape": .12, "p95_latency_ms": 220,
                         "pii_findings": 0, "monitoring_enabled": True, "rollback_ready": True})
    assert result["ready"] and result["blockers"] == []

def test_gate_names_blockers():
    result = pilot_gate({"valid_share": .80, "mape": .30, "p95_latency_ms": 900,
                         "pii_findings": 1, "monitoring_enabled": False, "rollback_ready": False})
    assert not result["ready"] and len(result["blockers"]) == 6

def test_dispatch_health_and_features():
    orders = seeded_orders()
    assert dispatch("GET", "/health", {}, orders)[0] == 200
    assert len(dispatch("GET", "/features", {}, orders)[1]["features"]) == 2

def test_dispatch_forecast_and_validation():
    orders = seeded_orders()
    assert dispatch("POST", "/forecast", {"store_id": "DET-02"}, orders)[1]["forecast_units"] == 92
    assert dispatch("POST", "/forecast", {}, orders)[0] == 422

def test_dispatch_unknown_route():
    assert dispatch("DELETE", "/forecast", {}, seeded_orders())[0] == 404
