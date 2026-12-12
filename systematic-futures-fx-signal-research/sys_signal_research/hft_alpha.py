"""HFT / ML alpha research on synthetic tick data (Optiver-style workflow).

Simulates a futures/equities tick stream with a latent short-horizon
alpha, builds point-in-time microstructure features (order-book
imbalance, trade-flow imbalance, microprice deviation, spread,
realised volatility), trains a walk-forward ridge model to predict
the next tick return, and backtests the signal with latency delay
and per-trade costs. All data is synthetic and seeded; nothing here
claims a live strategy, real market data, or HFT production results.
"""
from __future__ import annotations
import numpy as np

FEATURE_NAMES = ("book_imbalance","trade_imbalance","microprice_dev_bps","spread_bps","realised_vol_bps","return_lag_bps")

def generate_ticks(n=6000, seed=11):
    """Seeded synthetic ticks; latent alpha drives book/trade imbalance and next return."""
    if n < 500: raise ValueError("need at least 500 ticks")
    rng=np.random.default_rng(seed)
    alpha=np.zeros(n); 
    for i in range(1,n): alpha[i]=0.92*alpha[i-1]+rng.normal(0,1)
    alpha/=np.std(alpha)
    book=np.tanh(0.9*alpha+rng.normal(0,0.55,n))
    trade=np.tanh(0.7*alpha+rng.normal(0,0.65,n))
    spread=np.clip(1.2+0.35*np.abs(rng.normal(0,1,n)),0.4,4.0)  # bps
    micro_dev=0.55*book*spread+rng.normal(0,0.25,n)  # bps vs mid
    noise=rng.normal(0,2.2,n)  # bps
    ret_bps=np.empty(n); ret_bps[:-1]=1.15*alpha[:-1]+0.35*book[:-1]+noise[:-1]; ret_bps[-1]=noise[-1]
    mid=100*np.exp(np.cumsum(ret_bps)/1e4)
    return {"mid":mid,"return_bps":ret_bps,"book_imbalance":book,"trade_imbalance":trade,
            "microprice_dev_bps":micro_dev,"spread_bps":spread,"latent_alpha":alpha}

def build_features(ticks, vol_window=50):
    """Point-in-time features at tick t (uses data up to t only); label is return t->t+1."""
    r=ticks["return_bps"]; n=len(r)
    vol=np.array([np.std(r[max(0,i-vol_window+1):i+1]) for i in range(n)])
    lag=np.concatenate([[0.0],r[:-1]])
    X=np.column_stack([ticks["book_imbalance"],ticks["trade_imbalance"],ticks["microprice_dev_bps"],
                       ticks["spread_bps"],vol,lag])
    y=np.concatenate([r[1:],[np.nan]])  # next-tick return, unknown at t
    return X,y

def _ridge_fit(X,y,lam=10.0):
    mu,sd=X.mean(0),X.std(0); sd[sd==0]=1.0
    Z=(X-mu)/sd; ym=y.mean()
    w=np.linalg.solve(Z.T@Z+lam*np.eye(X.shape[1]), Z.T@(y-ym))
    return {"mu":mu,"sd":sd,"w":w,"ym":ym}
def _ridge_predict(model,X): return model["ym"]+((X-model["mu"])/model["sd"])@model["w"]

def walk_forward_predict(X,y,n_folds=5,lam=10.0):
    """Expanding-window forecasts; each fold trains strictly before it predicts."""
    n=len(y)-1  # last label is nan
    if n<1000: raise ValueError("too little data")
    preds=np.full(len(y),np.nan); start=n//2; edges=np.linspace(start,n,n_folds+1).astype(int)
    for k in range(n_folds):
        tr=np.arange(0,edges[k]); te=np.arange(edges[k],edges[k+1])
        preds[te]=_ridge_predict(_ridge_fit(X[tr],y[tr],lam),X[te])
    return preds

def information_coefficient(pred,y):
    m=np.isfinite(pred)&np.isfinite(y)
    if m.sum()<10 or np.std(pred[m])==0: return 0.0
    return float(np.corrcoef(pred[m],y[m])[0,1])

def latency_decay(pred,y,delays=(0,1,2,5,10)):
    """IC when the signal is acted on `delay` ticks late (edge should decay)."""
    out={}
    for d in delays:
        p=np.full_like(pred,np.nan,dtype=float)
        if d==0: p[:]=pred
        else: p[d:]=pred[:-d]
        out[int(d)]=information_coefficient(p,y)
    return out

def cost_aware_backtest(pred,y,spread_bps,cost_bps=0.35,threshold=0.0):
    """Long/short next tick by signal sign; pays half-spread + cost on position change."""
    pos=np.where(np.isfinite(pred),np.sign(pred-threshold),0.0)
    m=np.isfinite(pred)&np.isfinite(y); pos=np.where(m,pos,0.0)
    gross=pos*np.nan_to_num(y)
    turnover=np.abs(np.diff(np.concatenate([[0.0],pos])))
    costs=turnover*(0.5*np.nan_to_num(spread_bps)+cost_bps)
    net=gross-costs
    active=m.sum()
    return {"gross_bps":float(gross[m].sum()),"net_bps":float(net[m].sum()),
            "cost_bps_total":float(costs[m].sum()),"mean_net_bps_per_tick":float(net[m].mean()) if active else 0.0,
            "hit_rate":float(np.mean(np.sign(pred[m])==np.sign(y[m]))) if active else 0.0,
            "turnover":float(turnover[m].sum()),"n_active":int(active)}

def hft_alpha_report(n=6000,seed=11):
    ticks=generate_ticks(n,seed); X,y=build_features(ticks)
    pred=walk_forward_predict(X,y)
    return {"n_ticks":int(n),"features":list(FEATURE_NAMES),
            "ic":information_coefficient(pred,y),
            "latency_decay_ic":latency_decay(pred,y),
            "backtest":cost_aware_backtest(pred,y,ticks["spread_bps"]),
            "note":"synthetic seeded data only; no live HFT claim"}
