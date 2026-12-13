"""Decision-science analytics for direct and partnership channels.

Synthetic, seeded demonstration data only. The module mirrors a decision
scientist workflow: data-quality checks, EDA, correlation and multivariate
driver analysis, segmentation, time-series forecasting, model monitoring,
and a plain-language recommendation with expected impact.
"""
from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass


@dataclass(frozen=True)
class PartnerMonth:
    partner: str
    month: int
    leads: int
    quotes: int
    binds: int
    premium: float
    spend: float
    digital_share: float
    prior_claims_rate: float


def generate_partner_months(seed: int = 1374260357) -> list[PartnerMonth]:
    rng = random.Random(seed)
    partners = {
        "Direct": (4200, 0.52, 0.31, 1180, 0.72),
        "Strategic A": (2600, 0.58, 0.36, 1260, 0.48),
        "Strategic B": (1900, 0.47, 0.27, 1090, 0.39),
        "Agent Assist": (1500, 0.63, 0.41, 1320, 0.25),
    }
    rows: list[PartnerMonth] = []
    for partner, (base, quote_rate, bind_rate, premium, digital) in partners.items():
        for month in range(1, 25):
            seasonal = 1 + 0.08 * math.sin((month - 1) / 12 * 2 * math.pi)
            trend = 1 + month * (0.006 if partner != "Strategic B" else -0.002)
            leads = round(base * seasonal * trend * rng.uniform(0.94, 1.06))
            quotes = round(leads * min(0.85, max(0.2, quote_rate + rng.gauss(0, 0.015))))
            binds = round(quotes * min(0.8, max(0.1, bind_rate + rng.gauss(0, 0.012))))
            rows.append(PartnerMonth(
                partner, month, leads, quotes, binds,
                round(binds * premium * rng.uniform(0.97, 1.03), 2),
                round(leads * rng.uniform(18, 31), 2),
                round(min(0.95, max(0.05, digital + rng.gauss(0, 0.02))), 4),
                round(min(0.4, max(0.02, 0.14 + rng.gauss(0, 0.025))), 4),
            ))
    return rows


def quality_checks(rows: list[PartnerMonth]) -> dict:
    return {
        "rows": len(rows),
        "partners": len({r.partner for r in rows}),
        "months": len({r.month for r in rows}),
        "invalid_funnels": sum(not (r.leads >= r.quotes >= r.binds >= 0) for r in rows),
        "missing_or_negative": sum(r.premium < 0 or r.spend < 0 for r in rows),
        "complete": len(rows) == 96 and all(r.leads >= r.quotes >= r.binds for r in rows),
    }


def correlation(xs: list[float], ys: list[float]) -> float:
    mx, my = statistics.mean(xs), statistics.mean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
    return num / den if den else 0.0


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        m[col], m[pivot] = m[pivot], m[col]
        div = m[col][col]
        m[col] = [v / div for v in m[col]]
        for r in range(n):
            if r != col:
                factor = m[r][col]
                m[r] = [v - factor * p for v, p in zip(m[r], m[col])]
    return [m[i][-1] for i in range(n)]


def driver_model(rows: list[PartnerMonth]) -> dict:
    """OLS for bind rate using quote rate, digital share, claims, spend/lead."""
    x = [[1.0, r.quotes / r.leads, r.digital_share, r.prior_claims_rate, r.spend / r.leads] for r in rows]
    y = [r.binds / r.quotes for r in rows]
    xtx = [[sum(row[i] * row[j] for row in x) for j in range(5)] for i in range(5)]
    xty = [sum(row[i] * yy for row, yy in zip(x, y)) for i in range(5)]
    beta = _solve(xtx, xty)
    pred = [sum(b * v for b, v in zip(beta, row)) for row in x]
    ss_res = sum((a - b) ** 2 for a, b in zip(y, pred))
    ss_tot = sum((a - statistics.mean(y)) ** 2 for a in y)
    return {
        "coefficients": dict(zip(
            ["intercept", "quote_rate", "digital_share", "prior_claims_rate", "spend_per_lead"], beta)),
        "r_squared": 1 - ss_res / ss_tot,
        "mae": statistics.mean(abs(a - b) for a, b in zip(y, pred)),
    }


def segment_partners(rows: list[PartnerMonth]) -> list[dict]:
    out = []
    for partner in sorted({r.partner for r in rows}):
        subset = [r for r in rows if r.partner == partner]
        leads, quotes, binds = (sum(getattr(r, f) for r in subset) for f in ("leads", "quotes", "binds"))
        premium, spend = sum(r.premium for r in subset), sum(r.spend for r in subset)
        out.append({
            "partner": partner, "leads": leads, "quote_rate": quotes / leads,
            "bind_rate": binds / quotes, "premium_per_lead": premium / leads,
            "cost_per_bind": spend / binds,
            "segment": "Grow" if premium / leads >= 190 else "Optimize" if premium / leads >= 150 else "Fix",
        })
    return sorted(out, key=lambda d: d["premium_per_lead"], reverse=True)


def forecast_binds(rows: list[PartnerMonth], horizon: int = 3) -> dict:
    monthly = [sum(r.binds for r in rows if r.month == m) for m in range(1, 25)]
    # Hold out last 6 months; seasonal-naive plus damped trend from first 18.
    errors = []
    for idx in range(18, 24):
        trend = (statistics.mean(monthly[idx - 6:idx]) - statistics.mean(monthly[idx - 12:idx - 6])) / 6
        errors.append(abs(monthly[idx] - (monthly[idx - 12] + trend * 6)))
    annual_growth = statistics.mean(monthly[12:24]) - statistics.mean(monthly[0:12])
    forecast = [round(monthly[12 + i] + annual_growth) for i in range(horizon)]
    return {"history": monthly, "forecast": forecast, "holdout_mae": statistics.mean(errors)}


def monitor(rows: list[PartnerMonth]) -> dict:
    recent = [r for r in rows if r.month > 18]
    baseline = [r for r in rows if r.month <= 18]
    rate = lambda data: sum(r.binds for r in data) / sum(r.quotes for r in data)
    drift = rate(recent) - rate(baseline)
    return {"baseline_bind_rate": rate(baseline), "recent_bind_rate": rate(recent),
            "drift": drift, "alert": abs(drift) > 0.03}


def decision_report(rows: list[PartnerMonth] | None = None) -> dict:
    rows = rows or generate_partner_months()
    segments = segment_partners(rows)
    best, weakest = segments[0], segments[-1]
    return {
        "quality": quality_checks(rows),
        "correlations": {
            "digital_share_vs_bind_rate": correlation(
                [r.digital_share for r in rows], [r.binds / r.quotes for r in rows]),
            "prior_claims_vs_bind_rate": correlation(
                [r.prior_claims_rate for r in rows], [r.binds / r.quotes for r in rows]),
        },
        "driver_model": driver_model(rows),
        "segments": segments,
        "forecast": forecast_binds(rows),
        "monitoring": monitor(rows),
        "recommendation": (
            f"Grow {best['partner']} first (${best['premium_per_lead']:.2f} premium/lead); "
            f"fix {weakest['partner']} quote-to-bind quality before adding spend."
        ),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(decision_report(), indent=2))
