from investment_analysis.crypto_revenue_forecast import *
def test_revenue(): assert Month(1_000_000,100,0.5).revenue==5000
def test_growth(): r=forecast(100,0.1,100,1,3); assert r[1].volume==110.00000000000001 or abs(r[1].volume-110)<1e-9
def test_scenarios_order():
    s=scenarios(); assert s["downside"]<s["base"]<s["upside"]
def test_variance(): assert variance(110,100)["variance_pct"]==0.1
def test_sensitivity_positive(): assert all(v>0 for v in sensitivity().values())
def test_total(): assert total(forecast(100,0,100,1,2))==2
