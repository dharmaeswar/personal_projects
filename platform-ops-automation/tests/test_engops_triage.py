import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import pytest
from ops.engops_triage import (triage_incident, customer_impact,
                               release_gate, operational_summary)

def test_unknown_signal_escalates_not_guessed():
    r = triage_incident(["mystery"])
    assert r["category"] == "unknown" and r["escalate"] is True
    assert r["unknown_signals"] == ["mystery"]

def test_empty_signals_escalate():
    assert triage_incident([])["escalate"] is True

def test_worst_signal_wins_and_runbooks_dedup():
    r = triage_incident(["latency_spike", "error_rate_spike"])
    assert r["severity"] == "sev2" and r["category"] == "reliability"
    assert r["runbooks"][0] == "check-error-breakdown"

def test_customer_scale_bumps_severity():
    r = triage_incident(["latency_spike"], affected_customers=5000,
                        customer_facing=True)
    assert r["severity"] == "sev2"

def test_low_error_budget_bumps_and_caps_at_sev1():
    r = triage_incident(["error_rate_spike"], affected_customers=9999,
                        customer_facing=True, error_budget_remaining_pct=5)
    assert r["severity"] == "sev1" and r["escalate"] is True

def test_unknown_mixed_with_known_escalates():
    r = triage_incident(["pod_crash_loop", "mystery"])
    assert r["escalate"] is True and r["unknown_signals"] == ["mystery"]

def test_impact_zero_when_not_customer_facing():
    assert customer_impact(500, 1000, 60, customer_facing=False)["score"] == 0.0

def test_impact_bands_and_validation():
    assert customer_impact(500, 1000, 240)["band"] == "high"
    assert customer_impact(10, 10000, 10)["band"] == "low"
    with pytest.raises(ValueError):
        customer_impact(1, 0, 1)

def test_release_gate_all_pass():
    checks = {c: True for c in ("unit_tests", "validators",
              "monitoring_configured", "rollback_plan", "canary_defined")}
    assert release_gate(checks)["allowed"] is True

def test_release_gate_blocks_failed_missing_and_not_run():
    r = release_gate({"unit_tests": False, "validators": None})
    assert r["allowed"] is False
    assert "unit_tests" in r["failed"] and "validators" in r["not_run"]
    assert "rollback_plan" in r["missing"]

def test_summary_rollup():
    s = operational_summary([triage_incident(["error_rate_spike"]),
                             triage_incident(["latency_spike"])])
    assert s["total"] == 2 and s["by_severity"]["sev2"] == 1
    assert operational_summary([])["healthy"] is True
