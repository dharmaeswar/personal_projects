"""Cloud-spend and bookings/revenue forecasting (Dec 13, 2026 update).

Built for an Analytics Engineer role whose core work is forecasting
R&D infrastructure / cloud (GCP) spend, analysing where spend goes,
informing cloud-commitment purchases, and building the finance
analytics foundations that track bookings, revenue and billings.

All data is synthetic and passed in by the caller. This module makes
no GCP / cloud API calls and claims no production use; it is the
modelling layer that would sit on top of a billing export loaded
into the warehouse in this project. Money is handled in integer
cents internally so totals tie exactly; forecasts are plain
least-squares trend fits with a residual-based band, stated openly
rather than dressed up as a statistical model it is not.
"""
from __future__ import annotations

import math
from collections import defaultdict

SPEND_FIELDS = ("month", "service", "cost_cents")
BOOKING_FIELDS = ("month", "account", "bookings_cents",
                  "billings_cents", "revenue_cents")


def _month_ok(month):
    if not isinstance(month, str) or len(month) != 7 or month[4] != "-":
        return False
    year, mon = month[:4], month[5:]
    return year.isdigit() and mon.isdigit() and 1 <= int(mon) <= 12


def validate_rows(rows, fields):
    """Split rows into (clean, quarantined[(row, reason)]).

    A row is quarantined, never silently dropped, when a required
    field is missing, the month is not YYYY-MM, or a *_cents amount
    is not a non-negative int.
    """
    clean, quarantined = [], []
    for row in rows:
        reason = None
        for f in fields:
            if f not in row or row[f] in (None, ""):
                reason = f"missing field: {f}"
                break
        if reason is None and not _month_ok(row["month"]):
            reason = f"bad month: {row['month']!r}"
        if reason is None:
            for f in fields:
                if f.endswith("_cents"):
                    v = row[f]
                    if not isinstance(v, int) or isinstance(v, bool) or v < 0:
                        reason = f"bad amount {f}: {v!r}"
                        break
        if reason:
            quarantined.append((row, reason))
        else:
            clean.append(row)
    return clean, quarantined


def monthly_totals(rows, amount_field):
    """[(month, total_cents), ...] sorted by month."""
    totals = defaultdict(int)
    for r in rows:
        totals[r["month"]] += r[amount_field]
    return sorted(totals.items())


def spend_by_service(rows):
    """Where the spend goes: per-service total + share of total (%)."""
    totals = defaultdict(int)
    for r in rows:
        totals[r["service"]] += r["cost_cents"]
    grand = sum(totals.values())
    out = []
    for service, cents in sorted(totals.items(), key=lambda kv: -kv[1]):
        share = round(100.0 * cents / grand, 2) if grand else 0.0
        out.append({"service": service, "cost_cents": cents,
                    "share_pct": share})
    return out


def trend_forecast(series, horizon):
    """Least-squares trend forecast over [(month, cents), ...].

    Returns horizon dicts {step, forecast_cents, low_cents,
    high_cents} where the band is forecast +/- 1.96 * residual
    sigma (floored at 0). Needs at least 2 points; a flat series
    forecasts flat with a zero-width band.
    """
    if horizon < 1:
        raise ValueError("horizon must be >= 1")
    ys = [float(v) for _, v in series]
    n = len(ys)
    if n < 2:
        raise ValueError("need at least 2 monthly points to forecast")
    xs = list(range(n))
    mx, my = sum(xs) / n, sum(ys) / n
    denom = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denom
    intercept = my - slope * mx
    residuals = [y - (intercept + slope * x) for x, y in zip(xs, ys)]
    sigma = math.sqrt(sum(r * r for r in residuals) / n)
    out = []
    for step in range(1, horizon + 1):
        point = intercept + slope * (n - 1 + step)
        out.append({
            "step": step,
            "forecast_cents": max(0, round(point)),
            "low_cents": max(0, round(point - 1.96 * sigma)),
            "high_cents": max(0, round(point + 1.96 * sigma)),
            "slope_cents_per_month": round(slope),
        })
    return out


def scenario_forecast(last_month_cents, monthly_growth_pct, horizon):
    """Compound-growth scenario off the latest actual month."""
    if horizon < 1:
        raise ValueError("horizon must be >= 1")
    factor = 1.0 + monthly_growth_pct / 100.0
    return [{"step": s,
             "forecast_cents": round(last_month_cents * factor ** s)}
            for s in range(1, horizon + 1)]


def commitment_analysis(committed_cents, used_cents, discount_pct):
    """Cloud-commitment (e.g. GCP CUD) coverage and waste.

    committed: spend covered by the commitment at on-demand value.
    used: actual usage against it. Unused commitment is waste paid
    for anyway; usage above the commitment is on-demand overflow.
    Savings = discount on the used portion only.
    """
    if committed_cents < 0 or used_cents < 0:
        raise ValueError("amounts must be non-negative")
    if not 0 <= discount_pct <= 100:
        raise ValueError("discount_pct must be in [0, 100]")
    covered = min(committed_cents, used_cents)
    waste = committed_cents - covered
    overflow = used_cents - covered
    savings = round(covered * discount_pct / 100.0)
    coverage = round(100.0 * covered / used_cents, 2) if used_cents else 0.0
    return {"covered_cents": covered, "waste_cents": waste,
            "overflow_cents": overflow, "savings_cents": savings,
            "coverage_pct": coverage,
            "net_cost_cents": used_cents - savings + round(
                waste * (1 - discount_pct / 100.0))}


def bookings_metrics(rows):
    """Finance foundations: bookings vs billings vs recognised revenue.

    deferred_cents = billings - revenue (billed ahead of recognition;
    negative means revenue recognised ahead of billing).
    collection_ratio = billings / bookings.
    """
    bookings = sum(r["bookings_cents"] for r in rows)
    billings = sum(r["billings_cents"] for r in rows)
    revenue = sum(r["revenue_cents"] for r in rows)
    return {
        "bookings_cents": bookings,
        "billings_cents": billings,
        "revenue_cents": revenue,
        "deferred_cents": billings - revenue,
        "collection_ratio": round(billings / bookings, 4) if bookings else 0.0,
        "monthly": [
            {"month": m,
             "bookings_cents": dict(monthly_totals(rows, "bookings_cents"))[m],
             "billings_cents": dict(monthly_totals(rows, "billings_cents"))[m],
             "revenue_cents": dict(monthly_totals(rows, "revenue_cents"))[m]}
            for m in sorted({r["month"] for r in rows})],
    }


def forecast_report(spend_rows, booking_rows, horizon=3):
    """End-to-end: validate, aggregate, forecast, summarise.

    Quarantined rows are reported with reasons and excluded from
    every number, so a forecast never silently rests on bad data.
    """
    spend, spend_bad = validate_rows(spend_rows, SPEND_FIELDS)
    bookings, bookings_bad = validate_rows(booking_rows, BOOKING_FIELDS)
    series = monthly_totals(spend, "cost_cents")
    return {
        "spend_months": series,
        "spend_by_service": spend_by_service(spend),
        "spend_forecast": trend_forecast(series, horizon),
        "bookings": bookings_metrics(bookings),
        "quarantined": ([{"row": r, "reason": why} for r, why in spend_bad]
                        + [{"row": r, "reason": why}
                           for r, why in bookings_bad]),
    }


def forecast_accuracy(forecast_by_month, actual_by_month):
    """Score a past spend forecast against actuals (Dec 14, 2026).

    Both inputs are {month: cents}. Only months present in both are
    scored; months missing on either side are listed, never treated
    as zero. Returns per-month variance plus MAPE and signed bias
    (positive bias = forecast ran high), so a finance partner can
    see whether the model systematically over- or under-shoots.
    """
    months = sorted(set(forecast_by_month) & set(actual_by_month))
    if not months:
        raise ValueError("no overlapping months to score")
    rows = []
    for m in months:
        f, a = forecast_by_month[m], actual_by_month[m]
        rows.append({"month": m, "forecast_cents": f, "actual_cents": a,
                     "variance_cents": a - f,
                     "variance_pct": round(100.0 * (a - f) / f, 2) if f else None})
    scored = [r for r in rows if r["actual_cents"]]
    mape = (round(100.0 * sum(abs(r["forecast_cents"] - r["actual_cents"])
                              / r["actual_cents"] for r in scored)
                  / len(scored), 2) if scored else None)
    bias = (round(100.0 * sum(r["forecast_cents"] - r["actual_cents"]
                              for r in scored)
                  / sum(r["actual_cents"] for r in scored), 2)
            if scored else None)
    return {"monthly": rows, "mape_pct": mape, "bias_pct": bias,
            "unscored_forecast_months": sorted(
                set(forecast_by_month) - set(actual_by_month)),
            "unscored_actual_months": sorted(
                set(actual_by_month) - set(forecast_by_month))}


def finance_dashboard(spend_rows, booking_rows):
    """Dashboard-ready monthly table (Dec 14, 2026).

    One row per month joining validated cloud spend to bookings,
    billings and recognised revenue, with spend as a share of
    revenue — the compute-investment view a finance partner reads.
    Months present on only one side still appear, with the missing
    side as 0 and spend_share_of_revenue_pct None when revenue is 0.
    Quarantined rows are excluded and counted.
    """
    spend, spend_bad = validate_rows(spend_rows, SPEND_FIELDS)
    bookings, bookings_bad = validate_rows(booking_rows, BOOKING_FIELDS)
    spend_m = dict(monthly_totals(spend, "cost_cents"))
    book_m = {r["month"]: r for r in bookings_metrics(bookings)["monthly"]}
    out = []
    for m in sorted(set(spend_m) | set(book_m)):
        s = spend_m.get(m, 0)
        b = book_m.get(m, {"bookings_cents": 0, "billings_cents": 0,
                           "revenue_cents": 0})
        out.append({"month": m, "spend_cents": s,
                    "bookings_cents": b["bookings_cents"],
                    "billings_cents": b["billings_cents"],
                    "revenue_cents": b["revenue_cents"],
                    "spend_share_of_revenue_pct": (
                        round(100.0 * s / b["revenue_cents"], 2)
                        if b["revenue_cents"] else None)})
    return {"monthly": out,
            "quarantined_count": len(spend_bad) + len(bookings_bad)}
