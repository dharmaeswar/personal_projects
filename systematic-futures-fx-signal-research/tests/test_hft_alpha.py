import numpy as np, pytest
from sys_signal_research.hft_alpha import (build_features,cost_aware_backtest,generate_ticks,
 hft_alpha_report,information_coefficient,latency_decay,walk_forward_predict)

def test_seeded_reproducible():
    a,b=generate_ticks(1000,3),generate_ticks(1000,3)
    assert np.allclose(a["mid"],b["mid"]) and np.allclose(a["book_imbalance"],b["book_imbalance"])
def test_features_point_in_time_no_lookahead():
    t=generate_ticks(1200,4); X,y=build_features(t)
    t2={k:v.copy() for k,v in t.items()}; t2["return_bps"][800:]+=50; t2["book_imbalance"][800:]=0
    X2,_=build_features(t2)
    assert np.allclose(X[:799],X2[:799])  # future shock cannot change past features (vol window incl. lag)
def test_label_is_next_return():
    t=generate_ticks(800,5); X,y=build_features(t)
    assert np.allclose(y[:-1],t["return_bps"][1:]) and np.isnan(y[-1])
def test_walk_forward_out_of_sample_only():
    t=generate_ticks(3000,6); X,y=build_features(t); p=walk_forward_predict(X,y)
    assert np.all(np.isnan(p[:1499])) and np.isfinite(p[1600:-1]).all()
def test_ic_positive_on_latent_alpha_data():
    r=hft_alpha_report(6000,11); assert r["ic"]>0.15
def test_latency_decay_reduces_ic():
    t=generate_ticks(6000,11); X,y=build_features(t); p=walk_forward_predict(X,y)
    d=latency_decay(p,y); assert d[0]>d[10]
def test_costs_reduce_return():
    t=generate_ticks(4000,7); X,y=build_features(t); p=walk_forward_predict(X,y)
    bt=cost_aware_backtest(p,y,t["spread_bps"],cost_bps=1.0)
    assert bt["net_bps"]<bt["gross_bps"] and bt["cost_bps_total"]>0 and 0<=bt["hit_rate"]<=1
def test_perfect_forecast_ic_one():
    y=np.arange(100,dtype=float); assert information_coefficient(y.copy(),y)==pytest.approx(1.0)
def test_too_few_ticks_raises():
    with pytest.raises(ValueError): generate_ticks(100)
def test_report_shape():
    r=hft_alpha_report(3000,2); assert r["n_ticks"]==3000 and len(r["features"])==6 and "backtest" in r
