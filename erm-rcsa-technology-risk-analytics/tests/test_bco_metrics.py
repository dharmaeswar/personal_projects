import pytest
from erm_rcsa.bco_metrics import (govern_inventory, rationalization_candidates,
    monthly_reporting, ai_insights, dashboard_rows)
INV=[{"kri_id":"K1","name":"Failed controls","owner":"Ops","warning":3,"breach":5,"status":"ACTIVE","months_since_refresh":13},
     {"kri_id":"K2","name":"failed controls","owner":"Risk","warning":3,"breach":5,"status":"ACTIVE","months_since_refresh":2},
     {"kri_id":"K3","name":"Training completion %","owner":"HR","warning":95,"breach":90,"status":"ACTIVE","months_since_refresh":1,"higher_is_worse":False}]
def test_onboard_and_duplicate_rejected():
    inv=govern_inventory(INV,"ONBOARD","K4",name="New",owner="BCO",warning=1,breach=2)
    assert len(inv)==4 and inv[-1]["status"]=="ACTIVE"
    with pytest.raises(ValueError): govern_inventory(INV,"ONBOARD","K1",name="x",owner="y",warning=1,breach=2)
def test_retire_refresh_modify_and_unknown():
    assert govern_inventory(INV,"RETIRE","K1")[0]["status"]=="RETIRED"
    assert govern_inventory(INV,"REFRESH","K1")[0]["months_since_refresh"]==0
    assert govern_inventory(INV,"MODIFY","K1",breach=9)[0]["breach"]==9
    with pytest.raises(ValueError): govern_inventory(INV,"RETIRE","ZZ")
    with pytest.raises(ValueError): govern_inventory(INV,"DELETE","K1")
def test_rationalization():
    r=rationalization_candidates(INV); assert r["stale_refresh"]==["K1"]; assert r["duplicate_names"]==[["K1","K2"]]
def test_monthly_reporting():
    rep=monthly_reporting(INV,{"K1":{"value":6,"source_total":6},"K2":{"value":2,"source_total":3}})
    assert rep["breaches"]==["K1"] and rep["missing"]==["K3"] and rep["inaccurate"]==["K2"]
    assert rep["completeness_pct"]==66.7 and rep["challenge_queue"]==["K1","K2","K3"]
def test_lower_is_worse_breach():
    rep=monthly_reporting(INV,{"K3":{"value":88,"source_total":88}})
    assert "K3" in rep["breaches"]
def test_ai_insights_and_dashboard():
    ins=ai_insights({"K1":[1,1,1,1,1,9],"K2":[2,2,2,2,2,2]})
    assert [i["kri_id"] for i in ins]==["K1"] and ins[0]["z_score"]>2
    rep=monthly_reporting(INV,{"K1":{"value":6,"source_total":6}})
    rows=dashboard_rows(rep,ins); assert rows[0]["ai_insight"] and rows[1]["ai_insight"]==""
