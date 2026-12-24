import pytest
from bizhub.escrow_services import *
def test_transition():
 t=EscrowTransaction("E1",100); t.transition("validated"); t.transition("released"); assert t.status=="released"
def test_bad():
 with pytest.raises(ValueError): EscrowTransaction("E1",1).transition("released")
def test_metrics():
 a=EscrowTransaction("E1",100,"released"); b=EscrowTransaction("E2",50)
 assert performance_metrics([a,b])["release_rate"]==0.5
def test_controls(): assert control_checks(EscrowTransaction("E1",10))["passed"]
def test_control_fail(): assert not control_checks(EscrowTransaction("",-1))["passed"]
def test_obs(): assert observability_event(EscrowTransaction("E9",1))["trace"]=="escrow-E9"
def test_recovery(): assert "idempotency" in recovery_plan("timeout")
def test_gates(): assert quality_gates({k:True for k in ["unit","integration","api","regression","security","performance"]})["passed"]
def test_gates_missing(): assert "security" in quality_gates({"unit":True})["missing"]
def test_flow(): assert flow_measures(2,5,10,1)["deployment_success_rate"]==0.9
