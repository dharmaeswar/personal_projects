import math, random
from model_validation_suite.market_risk.timeseries import (
    log_returns, detect_outliers, variance_break, impute_missing,
    grade_series, adtv, historical_var, clean_for_var)

def series(n=200, seed=7):
    rng = random.Random(seed); p=[100.0]
    for _ in range(n-1): p.append(p[-1]*math.exp(rng.gauss(0,0.01)))
    return p

def test_log_returns_none():
    assert log_returns([100,None,101])[0] is None
def test_outlier_spike():
    v=[0.001]*50+[0.5]+[0.001]*50
    assert detect_outliers(v)[50]
def test_impute_short_gap():
    f,fl=impute_missing([100,None,None,103])
    assert fl[1] and abs(f[1]-101)<1e-9
def test_impute_long_gap_stays():
    f,_=impute_missing([100]+[None]*5+[110],max_gap=3)
    assert f[2] is None
def test_grade_clean_a():
    assert grade_series(series()) in ("A","B")
def test_grade_bad_d():
    assert grade_series([None]*50+[100]*50)=="D"
def test_adtv():
    assert adtv([10,20,30],window=2)==25
def test_historical_var():
    assert historical_var([-0.05]+[0.01]*99,0.99)==0.05
def test_clean_for_var_report():
    p=series(); p[50]=None; p[100]*=1.5
    kept,rep=clean_for_var(p)
    assert rep["imputed"]>=1 and rep["var99"]>0 and len(kept)>150
def test_variance_break():
    v=[0.001]*40+[0.05,-0.05]*10
    assert any(variance_break(v,window=20))
