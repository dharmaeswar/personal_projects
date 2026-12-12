from client_analytics.strategy_analytics import *
def rows(): return validate(generate())[0]
def test_generate_shape():
    r=generate(); assert len(r)==48 and len({x.segment for x in r})==4
def test_deterministic():
    assert generate()==generate()
def test_validate_queues_bad():
    bad=SegmentMonth("phone_support",1,100,150,10,6.0,-1)
    good,exc=validate([bad]+rows()[:2]); assert len(good)==2 and len(exc)==1 and len(exc[0][1])==3
def test_summary_shares_sum():
    s=segment_summary(rows()); assert abs(sum(v["share"] for v in s.values())-1)<1e-9
    assert all(0<v["first_contact_rate"]<1 for v in s.values())
def test_digital_grows_fastest():
    s=segment_summary(rows())
    assert max(s,key=lambda k:s[k]["growth_h2_vs_h1"])=="digital_self_service"
def test_driver_decomposition_exact():
    for seg in SEGMENTS:
        d=driver_decomposition(rows(),seg); assert abs(d["residual"])<1e-12
def test_business_case_scenarios():
    bc=business_case(); assert bc["downside"]["npv"]<bc["base"]["npv"]<bc["upside"]["npv"]
    assert 1<bc["base"]["payback_years"]<2
def test_business_case_no_payback():
    bc=business_case(investment=10_000_000,annual_savings=1000)
    assert bc["base"]["payback_years"] is None and bc["base"]["npv"]<0
def test_sql_reconcile():
    r=sql_reconcile(rows()); assert r["interaction_match"] and r["max_cost_gap"]<0.01 and r["segments"]==4
def test_storyline():
    lines=storyline(rows()); assert len(lines)==4 and "NPV" in lines[-1]
