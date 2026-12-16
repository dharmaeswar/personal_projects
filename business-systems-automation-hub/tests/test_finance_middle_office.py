import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import pytest
from bizhub.finance_middle_office import *

def test_requirement_uat_flow():
    r = Requirement("R1", "Reconcile settlements", "Middle Office")
    r.approve(); r.add_test("T1", "totals match"); r.add_test("T2", "exception queued")
    r.record_result("T1", True); r.record_result("T2", False)
    assert r.uat_pass_rate == 0.5
    with pytest.raises(ValueError): r.approve()
    with pytest.raises(KeyError): r.record_result("TX", True)

def test_traceability_gap_flagged():
    rows = traceability_matrix([Requirement("R1","a","Finance"), Requirement("R2","b","Risk")])
    assert all(r["gap"] == "no UAT test cases" for r in rows)

def test_cost_benefit_recommends_positive_npv():
    out = cost_benefit(100_000, 60_000, 10_000, 5)
    assert out["recommend"] and out["npv"] > 0 and out["payback_years"] == 2.0
    assert not cost_benefit(100_000, 5_000, 10_000, 3)["recommend"]

def test_ticket_sdlc_transitions():
    t = Ticket("INC1", "incident", "Feed delay")
    for s in ["triaged", "in_progress", "in_uat", "released", "closed"]: t.move(s, "bsa")
    assert t.state == "closed" and len(t.history) == 5
    with pytest.raises(ValueError): Ticket("C1","change","x").move("released","bsa")

def test_process_metrics():
    m = process_metrics([2, 3, 10], 4)
    assert m["within_target_rate"] == pytest.approx(2/3, abs=1e-3) and m["improvement_needed"]
    with pytest.raises(ValueError): process_metrics([], 4)
