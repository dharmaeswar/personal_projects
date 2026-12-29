from datetime import date
from compliance_model_risk.erm_register import Risk, trend, committee_summary

TODAY = date(2026, 12, 29)

def _risk(**kw):
    base = dict(risk_id="R1", business_unit="Health Plans", category="Operational",
                likelihood=4, impact=5, control_effectiveness=0.25,
                owner="A. Owner", narrative="n", evidence="e")
    base.update(kw)
    return Risk(**base)

def test_residual_and_material():
    r = _risk()
    assert r.inherent_score == 20 and r.residual_score == 15.0 and r.material

def test_strong_controls_reduce_residual():
    assert not _risk(control_effectiveness=0.9).material

def test_trend_rising():
    r = _risk(metrics=[("2026Q3", 100.0), ("2026Q4", 125.0)])
    assert trend(r) == 0.25

def test_trend_none_single_point():
    assert trend(_risk(metrics=[("2026Q4", 10.0)])) is None

def test_summary_flags_gaps_and_overdue():
    bad = _risk(risk_id="R2", owner="", evidence="",
                remediation_due=date(2026, 12, 1),
                metrics=[("2026Q3", 50.0), ("2026Q4", 60.0)])
    s = committee_summary([_risk(), bad], TODAY)
    assert s["material_risks"] == ["R1", "R2"]
    assert s["rising_trends"] == ["R2"]
    assert s["overdue_material"] == ["R2"]
    assert "missing owner" in s["reporting_gaps"]["R2"]
    assert s["by_business_unit"] == {"Health Plans": 2}
