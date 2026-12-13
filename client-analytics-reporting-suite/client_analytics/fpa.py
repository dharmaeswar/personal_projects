"""Bank FP&A analytics: budget variance, forecast, profitability, ratios.

Synthetic seeded monthly financials by line of business. Mirrors a bank
Financial Analyst workflow: monitor variances versus budget with
explanations, support budgeting/forecasting, evaluate product/line
profitability and concentration, and compute statement ratios.
Standard library only; all data synthetic, no real bank figures.
"""
import csv
import io
import random

LINES = ["Commercial Lending", "Residential Mortgages", "Deposits",
         "Treasury", "Wealth Fees"]
MONTHS = [f"2026-{m:02d}" for m in range(1, 13)]


def seed_financials(seed=7):
    """Monthly budget/actual revenue & expense per line (synthetic, $000s)."""
    rng = random.Random(seed)
    base = {ln: rng.uniform(800, 3200) for ln in LINES}
    rows = []
    for i, month in enumerate(MONTHS):
        for ln in LINES:
            budget_rev = base[ln] * (1 + 0.01 * i)
            actual_rev = budget_rev * rng.uniform(0.92, 1.09)
            budget_exp = budget_rev * rng.uniform(0.55, 0.68)
            actual_exp = budget_exp * rng.uniform(0.95, 1.08)
            rows.append(dict(month=month, line=ln,
                             budget_rev=round(budget_rev, 2),
                             actual_rev=round(actual_rev, 2),
                             budget_exp=round(budget_exp, 2),
                             actual_exp=round(actual_exp, 2)))
    return rows


def variance_report(rows, threshold_pct=5.0):
    """Budget-vs-actual variance per line/month with follow-up flags."""
    out = []
    for r in rows:
        for kind in ("rev", "exp"):
            budget, actual = r[f"budget_{kind}"], r[f"actual_{kind}"]
            var = actual - budget
            pct = 100.0 * var / budget if budget else 0.0
            # Revenue shortfall / expense overrun are adverse.
            adverse = (kind == "rev" and pct < -threshold_pct) or \
                      (kind == "exp" and pct > threshold_pct)
            out.append(dict(month=r["month"], line=r["line"], kind=kind,
                            budget=budget, actual=actual,
                            variance=round(var, 2), variance_pct=round(pct, 2),
                            flag="FOLLOW_UP" if adverse else "OK"))
    return out


def profitability(rows):
    """Line profitability, margin and revenue concentration share."""
    agg = {}
    for r in rows:
        a = agg.setdefault(r["line"], dict(rev=0.0, exp=0.0))
        a["rev"] += r["actual_rev"]; a["exp"] += r["actual_exp"]
    total_rev = sum(a["rev"] for a in agg.values())
    out = []
    for ln, a in sorted(agg.items()):
        profit = a["rev"] - a["exp"]
        out.append(dict(line=ln, revenue=round(a["rev"], 2),
                        expense=round(a["exp"], 2), profit=round(profit, 2),
                        margin_pct=round(100 * profit / a["rev"], 2),
                        concentration_pct=round(100 * a["rev"] / total_rev, 2)))
    return out


def forecast(rows, horizon=3):
    """Linear-trend forecast of total monthly profit (least squares)."""
    monthly = {}
    for r in rows:
        monthly[r["month"]] = monthly.get(r["month"], 0.0) + \
            r["actual_rev"] - r["actual_exp"]
    ys = [monthly[m] for m in sorted(monthly)]
    n = len(ys); xs = list(range(n))
    mx, my = sum(xs) / n, sum(ys) / n
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / \
        sum((x - mx) ** 2 for x in xs)
    intercept = my - slope * mx
    return [dict(period=n + h + 1,
                 forecast_profit=round(intercept + slope * (n + h), 2))
            for h in range(horizon)]


def ratios(rows):
    """Statement-style ratios from annual totals."""
    rev = sum(r["actual_rev"] for r in rows)
    exp = sum(r["actual_exp"] for r in rows)
    return dict(efficiency_ratio_pct=round(100 * exp / rev, 2),
                net_margin_pct=round(100 * (rev - exp) / rev, 2),
                revenue_total=round(rev, 2), expense_total=round(exp, 2))


def to_csv(records):
    """Excel-ready CSV text for a list of dict records."""
    if not records:
        return ""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(records[0].keys()))
    writer.writeheader(); writer.writerows(records)
    return buf.getvalue()


def management_summary(rows):
    var = variance_report(rows)
    prof = profitability(rows)
    return dict(follow_ups=sum(1 for v in var if v["flag"] == "FOLLOW_UP"),
                best_margin_line=max(prof, key=lambda p: p["margin_pct"])["line"],
                most_concentrated=max(prof, key=lambda p: p["concentration_pct"])["line"],
                ratios=ratios(rows), forecast=forecast(rows))
