from observability.business_systems_support import *

def tickets():
    return [Ticket("INC-1", "incident", 1, age_hours=30, root_cause="stale extract"),
            Ticket("REQ-1", "service_request", 3),
            Ticket("PRB-1", "problem", 2, root_cause="stale extract"),
            Ticket("INC-2", "incident", 2, root_cause="stale extract"),
            Ticket("CHG-1", "change", 2, status="closed")]

def test_translate_requirement_areas():
    assert translate_requirement("monthly finance report")["system_area"] == "reporting"
    assert translate_requirement("analyst role access")["system_area"] == "access_control"
    assert translate_requirement("vendor integration feed")["system_area"] == "integration"

def test_spec_has_acceptance_checks():
    assert len(translate_requirement("approval workflow")["acceptance"]) == 3

def test_triage_sla_breach_first():
    assert triage(tickets())[0].ticket_id == "INC-1"

def test_triage_excludes_closed():
    assert "CHG-1" not in [t.ticket_id for t in triage(tickets())]

def test_release_ready():
    checks = {k: True for k in ["uat_passed","defects_resolved","config_reviewed","access_reviewed","rollback_ready","stakeholder_notified"]}
    assert release_readiness(checks)["ready"]

def test_release_blockers_named():
    result = release_readiness({"uat_passed": True})
    assert not result["ready"] and "rollback_ready" in result["blockers"]

def test_access_segregation_of_duties():
    assert not access_change("u1", "admin", "sam", "sam")["approved"]

def test_access_approved_with_audit():
    result = access_change("u1", "analyst", "sam", "lee")
    assert result["approved"] and "lee approved" in result["audit"]

def test_automation_opportunities_recurring_cause():
    result = automation_opportunities(tickets())
    assert result == [{"root_cause": "stale extract", "count": 3, "action": "automate or fix permanently"}]

def test_support_report_counts():
    report = support_report(tickets())
    assert report["open"] == 4 and report["sla_breached"] == 1 and report["next_up"][0] == "INC-1"
