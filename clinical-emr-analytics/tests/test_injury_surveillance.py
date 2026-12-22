import pytest
from emr_analytics.injury_surveillance import *
def test_crude(): assert crude_rate(50,10000)==50
def test_crude_bad():
    with pytest.raises(ValueError): crude_rate(1,0)
def test_standardized():
    r=age_standardized_rate([(10,1000,0.5),(30,1000,0.5)])
    assert r==200
def test_weights():
    with pytest.raises(ValueError): age_standardized_rate([(1,100,0.5)])
def test_rr():
    r=rate_ratio(100,10000,50,10000); assert r["rate_ratio"]==2 and r["significant"]
def test_rr_null():
    r=rate_ratio(50,10000,50,10000); assert r["rate_ratio"]==1 and not r["significant"]
def test_or():
    r=odds_ratio(40,60,20,80); assert abs(r["odds_ratio"]-2.6667)<0.001
def test_trend():
    t=linear_trend([2020,2021,2022],[100,110,120]); assert t["slope_per_year"]==10
def test_intervention():
    e=intervention_effect(100,10000,60,10000); assert e["pct_change"]==-40
def test_table():
    t=surveillance_table([{"group":"a","cases":10,"population":10000},{"group":"b","cases":30,"population":10000}])
    assert t[0]["group"]=="b" and t[0]["rate"]==30
