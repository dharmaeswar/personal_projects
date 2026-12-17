import pytest
from emr_analytics.survival import *
def test_km():
 c=kaplan_meier([1,2,3,4],[1,1,0,1]); assert [r["survival"] for r in c]==[0.75,0.5,0.0]
def test_median(): assert median_survival(kaplan_meier([1,2,3],[1,1,1]))==2
def test_none(): assert median_survival(kaplan_meier([1,2],[0,0])) is None
def test_logrank_same():
 r=logrank([1,2,3],[1,1,1],[1,2,3],[1,1,1]); assert r["z"]==0 and r["p_value"]==1
def test_logrank_diff():
 r=logrank([1,1,2],[1,1,1],[5,6,7],[1,1,1]); assert r["z"]>0 and r["p_value"]<0.1
def test_bad():
 with pytest.raises(ValueError): kaplan_meier([],[])
def test_summary():
 s=summarize({"A":([1,2],[1,1])}); assert s["A"]["events"]==2
