"""Tests for the SR 11-7 validation assessment (sr117.py)."""

from compliance_model_risk.sr117 import (
    assess_conceptual_soundness,
    assess_ongoing_monitoring,
    assess_outcomes,
    sr117_assessment,
)


def _all_checks():
    return {
        "methodology_reviewed": True,
        "assumptions_documented": True,
        "data_quality_checked": True,
        "limitations_logged": True,
    }


# --- conceptual soundness ---

def test_conceptual_all_pass():
    r = assess_conceptual_soundness(_all_checks())
    assert r["status"] == "PASS"
    assert r["passed"] == 4 and r["total"] == 4 and r["missing"] == []


def test_conceptual_one_missing_is_conditional():
    checks = _all_checks()
    checks["limitations_logged"] = False
    r = assess_conceptual_soundness(checks)
    assert r["status"] == "CONDITIONAL"
    assert r["missing"] == ["limitations_logged"]


def test_conceptual_two_missing_is_fail():
    checks = _all_checks()
    checks["limitations_logged"] = False
    checks["data_quality_checked"] = False
    r = assess_conceptual_soundness(checks)
    assert r["status"] == "FAIL"
    assert r["passed"] == 2


# --- ongoing monitoring ---

def test_monitoring_pass_when_stable_and_current():
    r = assess_ongoing_monitoring(0.006, 2.9, 200, 365)
    assert r["status"] == "PASS"
    assert r["validation_overdue"] is False


def test_monitoring_conditional_on_overdue_validation():
    r = assess_ongoing_monitoring(0.006, 2.9, 400, 365)
    assert r["status"] == "CONDITIONAL"
    assert r["validation_overdue"] is True
    assert any("overdue" in x for x in r["reasons"])


def test_monitoring_fail_on_material_drift():
    r = assess_ongoing_monitoring(0.31, 2.9, 100, 365)
    assert r["status"] == "FAIL"


# --- outcomes analysis ---

def test_outcomes_pass_above_floors():
    r = assess_outcomes(0.787, 0.467, 0.776)
    assert r["status"] == "PASS"


def test_outcomes_conditional_below_floor():
    r = assess_outcomes(0.68, 0.467, 0.65)
    assert r["status"] == "CONDITIONAL"


def test_outcomes_fail_well_below_floor():
    r = assess_outcomes(0.55, 0.467, 0.50)
    assert r["status"] == "FAIL"


# --- roll-up ---

def test_sr117_verdict_is_worst_pillar():
    a = sr117_assessment(
        assess_conceptual_soundness(_all_checks()),
        assess_ongoing_monitoring(0.006, 2.9, 400, 365),
        assess_outcomes(0.787, 0.467, 0.776),
    )
    assert a["verdict"] == "CONDITIONAL"  # monitoring overdue
    assert a["pillars"]["conceptual_soundness"]["status"] == "PASS"
    assert a["pillars"]["outcomes_analysis"]["status"] == "PASS"
    assert any("overdue" in f for f in a["findings"])


def test_sr117_all_pass_gives_pass():
    a = sr117_assessment(
        assess_conceptual_soundness(_all_checks()),
        assess_ongoing_monitoring(0.006, 2.9, 200, 365),
        assess_outcomes(0.787, 0.467, 0.776),
    )
    assert a["verdict"] == "PASS"
    assert a["findings"] == []
