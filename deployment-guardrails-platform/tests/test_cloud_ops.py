from deployment_guardrails.cloud_ops import (
    capacity_check, change_risk, incident_triage, monitoring_coverage,
    patch_compliance, validate_iac_template)

GOOD = {"pinned_version": True, "remote_state_locking": True,
        "plan_approval_required": True, "public_exposure": False,
        "encryption_at_rest": True, "environment": "prod", "replicas": 3,
        "tags": {"owner": "cloud-ops", "environment": "prod", "cost_center": "cc1"}}

def test_good_template_passes():
    assert validate_iac_template(GOOD) == []

def test_unpinned_and_unlocked_flagged():
    bad = dict(GOOD, pinned_version=False, remote_state_locking=False)
    probs = validate_iac_template(bad)
    assert any("pinned" in p for p in probs)
    assert any("locking" in p for p in probs)

def test_public_exposure_and_encryption_flagged():
    bad = dict(GOOD, public_exposure=True, encryption_at_rest=False)
    probs = validate_iac_template(bad)
    assert any("public" in p for p in probs)
    assert any("encryption" in p for p in probs)

def test_missing_tags_flagged():
    probs = validate_iac_template(dict(GOOD, tags={"owner": "x"}))
    assert sum("missing required tag" in p for p in probs) == 2

def test_prod_single_replica_flagged():
    probs = validate_iac_template(dict(GOOD, replicas=1))
    assert any("availability" in p for p in probs)

def test_patch_compliance():
    r = patch_compliance([{"name": "a", "days_since_patch": 5},
                          {"name": "b", "days_since_patch": 45}])
    assert r["overdue"] == ["b"] and r["compliance_pct"] == 50.0

def test_patch_empty_is_compliant():
    assert patch_compliance([])["compliance_pct"] == 100.0

def test_capacity_levels_sorted():
    r = capacity_check([{"name": "a", "peak_utilization_pct": 50},
                        {"name": "b", "peak_utilization_pct": 92},
                        {"name": "c", "peak_utilization_pct": 75}])
    assert [x["level"] for x in r] == ["critical", "warn", "ok"]

def test_monitoring_coverage_missing():
    r = monitoring_coverage({"name": "svc", "signals": ["cpu"]})
    assert not r["covered"] and "memory" in r["missing_signals"]

def test_monitoring_coverage_full():
    r = monitoring_coverage({"name": "svc", "alert_owner": "ops",
        "runbook_url": "https://example.invalid/rb",
        "signals": ["cpu", "memory", "error_rate", "latency_p95", "disk"]})
    assert r["covered"]

def test_incident_p1():
    r = incident_triage({"customers_blocked": True})
    assert r["severity"] == "P1" and r["needs_postmortem"]

def test_incident_p3_off_hours():
    r = incident_triage({"degraded": True, "business_hours": False})
    assert r["severity"] == "P3"

def test_change_risk_high():
    r = change_risk({"environment": "prod", "touches_iam": True})
    assert r["level"] == "high" and r["approval_required"]

def test_change_risk_low():
    r = change_risk({"environment": "dev", "rollback_plan": "revert"})
    assert r["level"] == "low" and not r["approval_required"]
