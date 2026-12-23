"""Reporting & portfolio analytics over synthetic operations data.

Recurring/ad hoc reporting, data validation/QA, forecasting models with
forecast-accuracy monitoring, capacity/workload planning, financial
projections, trend/risk/opportunity flags, and an executive narrative.
Dashboard-ready rows are the data product Power BI/Tableau/Excel consume;
this module does not drive those tools. All data synthetic.
"""
from collections import defaultdict

METRICS = {
    "volume": "Completed work items in month (operational metric).",
    "cost": "Operating cost in month (financial metric).",
    "quality_rate": "Share of items passing QA first time (performance metric).",
    "forecast_error_pct": "Forecast vs actual volume error, percent.",
    "utilization": "Forecast workload divided by staffed capacity.",
}

def validate(rows):
    """Data validation / quality assurance: named defects, never silent drops."""
    bad, seen = [], set()
    for r in rows:
        key = (r["month"], r["portfolio"])
        if key in seen: bad.append((key, "duplicate"))
        seen.add(key)
        if r["volume"] < 0: bad.append((key, "negative_volume"))
        if r["cost"] < 0: bad.append((key, "negative_cost"))
        if not 0 <= r["quality_rate"] <= 1: bad.append((key, "bad_quality_rate"))
        if r["capacity"] <= 0: bad.append((key, "bad_capacity"))
        if r.get("forecast_volume") is None: bad.append((key, "missing_forecast"))
    return bad

def monthly_report(rows):
    """Recurring reporting solution: operational/financial/performance metrics by month."""
    g = defaultdict(list)
    for r in rows: g[r["month"]].append(r)
    out = []
    for month in sorted(g):
        v = g[month]
        vol = sum(r["volume"] for r in v); cost = sum(r["cost"] for r in v)
        fc = sum(r["forecast_volume"] for r in v); cap = sum(r["capacity"] for r in v)
        out.append({
            "month": month, "volume": vol, "cost": round(cost, 2),
            "cost_per_item": round(cost / vol, 2) if vol else 0.0,
            "quality_rate": round(sum(r["quality_rate"] * r["volume"] for r in v) / vol, 4) if vol else 0.0,
            "forecast_volume": fc,
            "forecast_error_pct": round((fc - vol) / vol * 100, 2) if vol else 0.0,
            "utilization": round(fc / cap, 4) if cap else 0.0,
        })
    return out

def adhoc(rows, portfolio):
    """Ad hoc reporting: one portfolio slice, same metric definitions."""
    return monthly_report([r for r in rows if r["portfolio"] == portfolio])

def forecast_next(report, growth=0.0):
    """Predictive analysis: least-squares trend on historical volume + growth scenario.

    Supports capacity planning, workload management and financial projections:
    projected volume, required capacity at 90% utilization, projected cost
    at the latest cost-per-item.
    """
    ys = [r["volume"] for r in report]; n = len(ys)
    if n < 2: raise ValueError("need at least 2 months")
    xs = list(range(n)); mx = sum(xs) / n; my = sum(ys) / n
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    proj = (my + slope * (n - mx)) * (1 + growth)
    cpi = report[-1]["cost_per_item"]
    return {
        "projected_volume": round(proj, 1),
        "required_capacity_at_90pct": round(proj / 0.9, 1),
        "projected_cost": round(proj * cpi, 2),
        "trend_per_month": round(slope, 2),
    }

def refine_forecast(report):
    """Monitor forecast accuracy; recommend methodology refinement on bias."""
    errs = [r["forecast_error_pct"] for r in report]
    bias = round(sum(errs) / len(errs), 2) if errs else 0.0
    mape = round(sum(abs(e) for e in errs) / len(errs), 2) if errs else 0.0
    action = ("reduce forecast by bias" if bias > 5 else
              "raise forecast by bias" if bias < -5 else "keep methodology")
    return {"bias_pct": bias, "mape_pct": mape, "recommendation": action}

def flags(report):
    """Trends, risks and opportunities for strategic, data-driven decisions."""
    out = []
    if len(report) >= 2:
        d = report[-1]["volume"] - report[-2]["volume"]
        out.append(("growth_opportunity" if d > 0 else "volume_risk", d))
        q = round((report[-1]["quality_rate"] - report[-2]["quality_rate"]) * 100, 2)
        out.append(("quality_improving" if q >= 0 else "quality_risk", q))
    if report and report[-1]["utilization"] > 1:
        out.append(("capacity_risk", report[-1]["utilization"]))
    return out

def executive_narrative(report, proj):
    """Clear, concise, actionable recommendation for leadership / executive decision-making."""
    last = report[-1]
    return (f"{last['month']}: volume {last['volume']}, quality "
            f"{last['quality_rate']*100:.1f}%, cost/item ${last['cost_per_item']:.2f}, "
            f"forecast error {last['forecast_error_pct']:+.1f}%. Next month projected "
            f"volume {proj['projected_volume']:.0f}; staff capacity "
            f"{proj['required_capacity_at_90pct']:.0f} and budget "
            f"${proj['projected_cost']:,.0f} to protect quality and growth.")
