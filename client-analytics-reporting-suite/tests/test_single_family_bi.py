from client_analytics.single_family_bi import validate,kpis,by_state,trend,narrative,METRICS
def loan(i,state="TX",dpd=0,upb=200000,status="active"):
    return {"loan_id":i,"state":state,"dpd":dpd,"upb":upb,"orig_balance":210000,"status":status}
LOANS=[loan(1),loan(2,dpd=30),loan(3,state="NY",dpd=60),loan(4,state="NY",status="prepaid")]
def test_validate_clean(): assert validate(LOANS)==[]
def test_validate_dup(): assert (1,"duplicate") in validate(LOANS+[loan(1)])
def test_validate_bad(): assert validate([loan(9,dpd=45,upb=-1,state="")])
def test_kpis():
    k=kpis(LOANS); assert k["active"]==3 and k["delinquency_rate"]==round(2/3,4)
def test_kpis_empty(): assert kpis([])["active"]==0
def test_by_state(): assert by_state(LOANS)["NY"]["active"]==1
def test_trend_mom():
    rows=trend([("2026-11",[loan(1),loan(2)]),("2026-12",LOANS)])
    assert rows[0]["delinq_mom_pp"] is None and rows[1]["delinq_mom_pp"]>0
def test_narrative(): assert "active loans" in narrative(trend([("2026-12",LOANS)]))
def test_metrics_defined(): assert len(METRICS)==4 and all(METRICS.values())
def test_origination(): assert kpis(LOANS)["origination_volume"]==840000
