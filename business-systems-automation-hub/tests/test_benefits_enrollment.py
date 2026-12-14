import pytest
from bizhub.benefits_enrollment import BenefitsEnrollmentService, EnrollmentError

def svc():
    s = BenefitsEnrollmentService()
    s.create("EMP-1", "dental", 4200, "analyst", "k1")
    return s

def test_create_draft():
    assert svc().get(1)["status"] == "DRAFT"

def test_idempotent_replay_no_duplicate():
    s = svc(); again = s.create("EMP-1", "dental", 4200, "analyst", "k1")
    assert again["id"] == 1 and len(s.report()) == 1

def test_unknown_plan_rejected():
    with pytest.raises(EnrollmentError): svc().create("E", "pet", 1, "a")

def test_negative_premium_rejected():
    with pytest.raises(EnrollmentError): svc().create("E", "life", -1, "a")

def test_happy_path_workflow():
    s = svc()
    for status in ["SUBMITTED", "APPROVED", "ENROLLED"]:
        row = s.transition(1, status, "reviewer")
    assert row["status"] == "ENROLLED"

def test_illegal_transition_409():
    with pytest.raises(EnrollmentError) as e: svc().transition(1, "ENROLLED", "r")
    assert e.value.status == 409

def test_missing_enrollment_404():
    with pytest.raises(EnrollmentError) as e: svc().get(99)
    assert e.value.status == 404

def test_sql_report_groups_plan_status():
    s = svc(); s.create("EMP-2", "dental", 3800, "analyst")
    assert s.report()[0]["n"] == 2 and s.report()[0]["total"] == 8000

def test_dispatch_create_get_report():
    s = BenefitsEnrollmentService()
    code, row = s.dispatch("POST", "/api/enrollments", {"employee_ref":"E1","plan":"vision","premium_cents":900,"actor":"a"})
    assert code == 201 and s.dispatch("GET", f"/api/enrollments/{row['id']}", {})[0] == 200
    assert s.dispatch("GET", "/api/enrollments/report", {})[1]["report"][0]["plan"] == "vision"

def test_dispatch_errors():
    s = svc()
    assert s.dispatch("POST", "/api/enrollments/1/transition", {"to_status":"ENROLLED","actor":"r"})[0] == 409
    assert s.dispatch("GET", "/nope", {})[0] == 404
