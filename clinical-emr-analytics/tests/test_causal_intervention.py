import pytest
from emr_analytics.causal_intervention import did, trend_slope, pre_trend_ok, intervention_report

def test_did_positive():
    r=did([10,11,9,10],[7,8,6,7],[10,10,11,9],[10,11,10,9])
    assert r["estimate"]==pytest.approx(-3.0); assert r["significant"]
def test_did_null():
    r=did([10,12,8,10],[10,12,8,10],[10,12,8,10],[10,12,8,10])
    assert r["estimate"]==0; assert not r["significant"]
def test_trend():
    assert trend_slope([1,2,3,4])==pytest.approx(1.0)
    assert trend_slope([4,3,2,1])==pytest.approx(-1.0)
def test_pretrend():
    assert pre_trend_ok([1,2,3],[2,3,4]); assert not pre_trend_ok([1,2,3],[3,2,1])
def test_report():
    r=intervention_report([10,11,9],[7,8,6],[10,10,11],[10,11,10],[10,10,10],[10,10,10])
    assert r["pre_trend_ok"] and "Synthetic" in r["narrative"]
def test_small_raises():
    with pytest.raises(ValueError): did([1],[1,2],[1,2],[1,2])
