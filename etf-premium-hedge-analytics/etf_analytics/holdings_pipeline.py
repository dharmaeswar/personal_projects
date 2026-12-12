"""ETF holdings data pipeline: ingest, validate, deduplicate, publish.

Built Dec 12, 2026 for Nasdaq ETF Solutions Data Engineer (R0027520):
scalable pipelines over large financial datasets, data quality checks,
and repeatable research-ready outputs. Synthetic data only.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Holding:
    fund: str
    ticker: str
    shares: float
    weight_pct: float
    as_of: str


def validate(rows):
    """Return (clean, errors); reject bad weights/shares/missing keys."""
    clean, errors = [], []
    for i, r in enumerate(rows):
        try:
            h = Holding(str(r["fund"]).strip(), str(r["ticker"]).strip().upper(),
                        float(r["shares"]), float(r["weight_pct"]), str(r["as_of"]))
        except (KeyError, TypeError, ValueError):
            errors.append((i, "malformed")); continue
        if not h.fund or not h.ticker:
            errors.append((i, "missing key"))
        elif h.shares < 0 or not 0 <= h.weight_pct <= 100:
            errors.append((i, "out of range"))
        else:
            clean.append(h)
    return clean, errors


def dedupe(holdings):
    """Keep last record per (fund, ticker, as_of)."""
    seen = {}
    for h in holdings:
        seen[(h.fund, h.ticker, h.as_of)] = h
    return sorted(seen.values(), key=lambda h: (h.fund, -h.weight_pct))


def fund_quality(holdings):
    """Per-fund weight sum and completeness flag (sums near 100%)."""
    totals = {}
    for h in holdings:
        totals[h.fund] = totals.get(h.fund, 0.0) + h.weight_pct
    return {f: {"weight_sum": round(t, 4), "complete": abs(t - 100.0) <= 1.0}
            for f, t in sorted(totals.items())}


def top_holdings(holdings, fund, n=10):
    return [h for h in dedupe(holdings) if h.fund == fund][:n]


def run_pipeline(rows):
    clean, errors = validate(rows)
    deduped = dedupe(clean)
    return {"rows_in": len(rows), "rows_out": len(deduped),
            "rejected": len(errors), "errors": errors,
            "quality": fund_quality(deduped), "holdings": deduped}
