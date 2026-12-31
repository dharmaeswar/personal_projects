"""Synthetic budget-planning forecasts: revenue, expense, balance sheet.

Added Dec 31, 2026 for a quantitative-engineering budget-planning role.
All data is synthetic and seeded; no real firm financials. Methods:
AR(1)+seasonal time-series forecast, CUSUM structural-break scan,
two-regime mean split, Monte Carlo scenario paths, and split-conformal
prediction intervals calibrated on rolling-origin backtest residuals.
"""
import math, random, statistics

def synthetic_series(n=72, seed=7, break_at=48):
    rng = random.Random(seed); rev, exp = [], []
    for t in range(n):
        seas = 8*math.sin(2*math.pi*t/12)
        level = 100 + 0.4*t + (12 if t >= break_at else 0)
        r = level + seas + rng.gauss(0, 3)
        e = 0.72*r + 4*math.cos(2*math.pi*t/12) + rng.gauss(0, 2)
        rev.append(round(r, 3)); exp.append(round(e, 3))
    bal = [round(500 + sum(rev[:i+1]) - sum(exp[:i+1]), 3) for i in range(n)]
    return {"revenue": rev, "expense": exp, "balance": bal}

def ar1_forecast(y, horizon=12):
    """OLS AR(1) with intercept + monthly seasonal means of residuals."""
    x, t = y[:-1], y[1:]; mx, mt = statistics.mean(x), statistics.mean(t)
    phi = sum((a-mx)*(b-mt) for a, b in zip(x, t)) / sum((a-mx)**2 for a in x)
    c = mt - phi*mx
    resid = [b - (c + phi*a) for a, b in zip(x, t)]
    seas = [statistics.mean([resid[i] for i in range(len(resid)) if i % 12 == m] or [0]) for m in range(12)]
    out, last = [], y[-1]
    for h in range(horizon):
        last = c + phi*last + seas[(len(y)+h) % 12]; out.append(round(last, 3))
    return {"phi": round(phi, 4), "intercept": round(c, 4), "forecast": out, "residuals": resid}

def cusum_break(y):
    """Largest |CUSUM| split point as structural-break candidate."""
    mu = statistics.mean(y); s, best = 0.0, (0, 0.0)
    for i, v in enumerate(y[:-1]):
        s += v - mu
        if abs(s) > abs(best[1]): best = (i+1, s)
    i = best[0]
    return {"break_index": i, "cusum": round(best[1], 3),
            "mean_before": round(statistics.mean(y[:i]), 3),
            "mean_after": round(statistics.mean(y[i:]), 3)}

def monte_carlo_scenarios(y, horizon=12, paths=2000, seed=11, shock=0.0):
    fit = ar1_forecast(y, horizon); sd = statistics.pstdev(fit["residuals"])
    rng = random.Random(seed); totals = []
    for _ in range(paths):
        last, tot = y[-1], 0.0
        for h in range(horizon):
            last = fit["intercept"] + fit["phi"]*last + rng.gauss(shock, sd); tot += last
        totals.append(tot)
    totals.sort()
    q = lambda p: round(totals[min(paths-1, int(p*paths))], 3)
    return {"p10": q(.10), "p50": q(.50), "p90": q(.90), "residual_sd": round(sd, 3)}

def conformal_interval(y, alpha=0.10, horizon=12):
    """Split-conformal band: backtest residual quantile around forecast."""
    errs = []
    for cut in range(36, len(y)-6, 6):
        f = ar1_forecast(y[:cut], 6)["forecast"]
        errs += [abs(a-b) for a, b in zip(y[cut:cut+6], f)]
    errs.sort(); k = min(len(errs)-1, math.ceil((len(errs)+1)*(1-alpha))-1)
    half = errs[k]; fc = ar1_forecast(y, horizon)["forecast"]
    return {"half_width": round(half, 3), "lower": [round(v-half,3) for v in fc],
            "upper": [round(v+half,3) for v in fc], "calibration_n": len(errs)}

def budget_report():
    d = synthetic_series(); out = {}
    for k in ("revenue", "expense"):
        out[k] = {"forecast12": ar1_forecast(d[k])["forecast"],
                  "break": cusum_break(d[k]),
                  "scenarios": monte_carlo_scenarios(d[k]),
                  "conformal": conformal_interval(d[k])}
    out["balance_last"] = d["balance"][-1]
    out["note"] = "synthetic seeded data; not real firm financials"
    return out

if __name__ == "__main__":
    import json; print(json.dumps(budget_report(), indent=2))
