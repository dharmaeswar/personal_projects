import pytest
from bas_controller.ems import *
OK=Reading("CR1","cleanroom","2026-12-10T08:00",22.0,45.0,15.0)
BAD=Reading("CR1","cleanroom","2026-12-10T09:00",26.0,45.0,4.0)
def test_in_spec(): assert check_reading(OK)==[]
def test_excursion_reasons():
    r=check_reading(BAD); assert len(r)==2
    assert any("temperature" in x for x in r) and any("pressure" in x for x in r)
def test_warehouse_pressure_floor():
    assert check_reading(Reading("WH1","warehouse","t",20,40,0))==[]
def test_alarm_workflow():
    a=Alarm("CR1","t",["x"]); a.acknowledge("tech1"); a.close("door left open")
    assert a.state=="closed" and a.ack_by=="tech1"
def test_alarm_order_enforced():
    a=Alarm("CR1","t",["x"])
    with pytest.raises(ValueError): a.close("note")
    a.acknowledge("u")
    with pytest.raises(ValueError): a.close("")
def test_audit_chain_verifies_and_detects_edit():
    tr=AuditTrail(); tr.append("u","ack","CR1","t1"); tr.append("u","close","CR1","t2")
    assert tr.verify()
    tr.entries[0]["detail"]="tampered"; assert not tr.verify()
def test_trend_summary():
    s=trend_summary([OK,BAD]); assert s["CR1"]["readings"]==2
    assert s["CR1"]["excursions"]==1 and s["CR1"]["pressure_min"]==4.0
def test_excursions_to_alarms_with_audit():
    tr=AuditTrail(); alarms=excursions_to_alarms([OK,BAD],tr)
    assert len(alarms)==1 and len(tr.entries)==1 and tr.verify()
