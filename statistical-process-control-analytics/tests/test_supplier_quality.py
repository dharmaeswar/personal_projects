import pytest
from spc.supplier_quality import (
    SupplierRecord, defect_ppm, lot_reject_rate, on_time_rate,
    risk_score, risk_tier, dashboard_rows,
)

GOOD = SupplierRecord("Alpha", 100, 1, 100000, 50, 50, 49, 1, 0)
BAD = SupplierRecord("Beta", 50, 8, 20000, 200, 40, 30, 6, 5)


def test_defect_ppm():
    assert defect_ppm(GOOD) == 500.0
    assert defect_ppm(BAD) == 10000.0


def test_rates():
    assert lot_reject_rate(BAD) == 0.16
    assert on_time_rate(GOOD) == 0.98


def test_invalid_inputs():
    with pytest.raises(ValueError):
        defect_ppm(SupplierRecord("X", 1, 0, 0, 0, 1, 1, 0, 0))
    with pytest.raises(ValueError):
        on_time_rate(SupplierRecord("X", 1, 0, 10, 0, 0, 0, 0, 0))


def test_risk_ordering_and_tiers():
    assert risk_score(BAD) > risk_score(GOOD)
    assert risk_tier(risk_score(BAD)) == "high"
    assert risk_tier(risk_score(GOOD)) == "low"
    assert risk_tier(45) == "medium"


def test_dashboard_rows_sorted_with_actions():
    rows = dashboard_rows([GOOD, BAD])
    assert rows[0]["supplier"] == "Beta"
    assert rows[0]["recommended_action"] == "audit_and_capa_review"
    assert rows[1]["recommended_action"] == "routine_monitoring"
    assert set(rows[0]) >= {"defect_ppm", "risk_score", "risk_tier"}
