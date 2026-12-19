import pytest
from model_validation_suite.equity_derivatives.controls import *

def test_barrier_itm():
    assert barrier_call_payoff(110,100,130,1000)==100
def test_barrier_knockout():
    assert barrier_call_payoff(131,100,130)==0
    assert barrier_call_payoff(110,100,130,knocked_out=True)==0
def test_barrier_invalid():
    with pytest.raises(ValueError): barrier_call_payoff(100,120,110)
def test_autocall():
    assert autocallable_payoff(105,100,.08)==1.08
def test_autocall_protected():
    assert autocallable_payoff(80,100,.08)==1.04
def test_autocall_loss():
    assert autocallable_payoff(50,100,.08)==.5
def test_delta_bounds_monotonic():
    ds=[bs_call_delta(s,100,.03,.2,1) for s in (50,100,150)]
    assert ds==sorted(ds) and all(0<=d<=1 for d in ds)
def test_lifecycle_ok():
    assert validate_trade_lifecycle(["DRAFT","PRICED","BOOKED","CONFIRMED","SETTLED"]).ok
def test_lifecycle_bad():
    r=validate_trade_lifecycle(["DRAFT","SETTLED"])
    assert not r.ok and r.errors
def test_gate_approved():
    assert release_gate(tests_passed=10,tests_total=10,parity_error=0,limit_breaches=0,owner_approved=True)["approved"]
def test_gate_blockers_all():
    r=release_gate(tests_passed=9,tests_total=10,parity_error=.1,limit_breaches=2,owner_approved=False)
    assert not r["approved"] and len(r["blockers"])==4
