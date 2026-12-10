from erm_rcsa.audit_analytics import (
    audit_scope_score, continuous_monitoring, detect_anomalies,
    rank_audit_scope, scope_band)

UNIT = {"name": "Payments", "residual_risk": 20, "failed_controls": 3,
        "kri_breaches": 2, "months_since_audit": 18, "txn_volume": 50000}


def test_scope_score_bounds_and_band():
    s = audit_scope_score(UNIT)
    assert 0 < s <= 100 and scope_band(s) in {"High", "Medium", "Low"}
    worst = audit_scope_score({**UNIT, "residual_risk": 25,
                               "failed_controls": 9, "kri_breaches": 9,
                               "months_since_audit": 99, "txn_volume": 10**9})
    assert worst == 100.0 and scope_band(worst) == "High"
    assert scope_band(10) == "Low" and scope_band(40) == "Medium"


def test_rank_orders_highest_first():
    low = {**UNIT, "name": "Low", "residual_risk": 2, "failed_controls": 0,
           "kri_breaches": 0, "months_since_audit": 1, "txn_volume": 10}
    ranked = rank_audit_scope([low, UNIT])
    assert ranked[0]["name"] == "Payments"
    assert ranked[0]["scope_score"] > ranked[1]["scope_score"]


TXNS = [
    {"id": "T1", "amount": 1200.50, "date": "2026-12-07",
     "requester": "a", "approver": "b", "vendor": "V1"},
    {"id": "T2", "amount": 1200.50, "date": "2026-12-07",
     "requester": "a", "approver": "b", "vendor": "V1"},
    {"id": "T3", "amount": 10000.0, "date": "2026-12-05",  # Saturday
     "requester": "c", "approver": "c", "vendor": "V2"},
    {"id": "T4", "amount": 900.0, "date": "2026-12-08",
     "requester": "a", "approver": "b", "vendor": "V3"},
    {"id": "T5", "amount": 1100.0, "date": "2026-12-08",
     "requester": "a", "approver": "b", "vendor": "V3"},
]


def test_anomaly_tests_flag_with_reasons():
    flags = {f["txn_id"]: f["reasons"] for f in detect_anomalies(TXNS)}
    assert "possible duplicate posting" in flags["T1"]
    assert "round-dollar amount" in flags["T3"]
    assert "weekend posting" in flags["T3"]
    assert any("segregation" in r for r in flags["T3"])
    assert "T4" not in flags


def test_continuous_monitoring_summary():
    s = continuous_monitoring(TXNS)
    assert s["transactions_tested"] == 5
    assert s["exceptions"] >= 3
    assert s["exception_rate_pct"] == round(100 * s["exceptions"] / 5, 2)
    assert continuous_monitoring([])["exception_rate_pct"] == 0.0
