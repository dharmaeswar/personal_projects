"""Paid-marketing ROAS measurement pipeline (added Dec 12, 2026).

Models the production measurement job behind a paid-marketing platform:
daily spend/revenue rows by line of business and channel are validated,
aggregated into ROAS, adjusted by self-serve incrementality scalars, and
checked before a measurement change ships. A governed metric registry
(semantic layer) defines each metric once so tools and people query the
same numbers. All data is synthetic/seeded; this mirrors the shape of a
PySpark batch job (partition by date, dedupe on key, aggregate, reconcile)
in plain Python with no Spark cluster claimed.
"""
from __future__ import annotations

import math
import random
from collections import defaultdict
from datetime import date, timedelta

REQUIRED_FIELDS = ("day", "line_of_business", "channel", "spend", "revenue")


def synthetic_daily_rows(seed: int = 42, days: int = 14) -> list[dict]:
    """Seeded daily spend/revenue rows for 3 lines of business x 3 channels."""
    rng = random.Random(seed)
    base_roas = {"paid_search": 3.2, "paid_social": 2.1, "display": 1.4}
    rows = []
    start = date(2026, 11, 23)
    for offset in range(days):
        day = start + timedelta(days=offset)
        for lob in ("rides", "eats", "freight"):
            for channel, roas in base_roas.items():
                spend = round(rng.uniform(800, 4000), 2)
                revenue = round(spend * roas * rng.uniform(0.9, 1.1), 2)
                rows.append({"day": day.isoformat(), "line_of_business": lob,
                             "channel": channel, "spend": spend,
                             "revenue": revenue})
    return rows


def validate_rows(rows: list[dict]) -> dict:
    """Data-quality gate: schema, ranges, duplicate keys, zero-spend revenue."""
    errors: list[str] = []
    seen: set[tuple] = set()
    for i, row in enumerate(rows):
        for field in REQUIRED_FIELDS:
            if field not in row or row[field] in (None, ""):
                errors.append(f"row {i}: missing {field}")
        if errors and errors[-1].startswith(f"row {i}"):
            continue
        key = (row["day"], row["line_of_business"], row["channel"])
        if key in seen:
            errors.append(f"row {i}: duplicate key {key}")
        seen.add(key)
        if row["spend"] < 0 or row["revenue"] < 0:
            errors.append(f"row {i}: negative spend/revenue")
        if row["spend"] == 0 and row["revenue"] > 0:
            errors.append(f"row {i}: revenue with zero spend")
        try:
            date.fromisoformat(str(row["day"]))
        except ValueError:
            errors.append(f"row {i}: bad day {row['day']!r}")
    return {"ok": not errors, "errors": errors, "row_count": len(rows)}


def compute_roas(rows: list[dict],
                 incrementality_scalars: dict[str, float] | None = None) -> list[dict]:
    """Aggregate spend/revenue by line of business + channel into ROAS.

    Incremental ROAS applies a self-serve scalar per channel (the share of
    attributed revenue judged truly incremental, e.g. from a geo holdout):
    incremental_roas = roas * scalar. Scalars must lie in [0, 1].
    """
    scalars = incrementality_scalars or {}
    for channel, scalar in scalars.items():
        if not 0.0 <= scalar <= 1.0:
            raise ValueError(f"scalar for {channel} outside [0,1]: {scalar}")
    totals: dict[tuple, dict] = defaultdict(lambda: {"spend": 0.0, "revenue": 0.0})
    for row in rows:
        bucket = totals[(row["line_of_business"], row["channel"])]
        bucket["spend"] += float(row["spend"])
        bucket["revenue"] += float(row["revenue"])
    out = []
    for (lob, channel), t in sorted(totals.items()):
        roas = t["revenue"] / t["spend"] if t["spend"] else math.nan
        scalar = scalars.get(channel, 1.0)
        out.append({"line_of_business": lob, "channel": channel,
                    "spend": round(t["spend"], 2),
                    "revenue": round(t["revenue"], 2),
                    "roas": round(roas, 4) if t["spend"] else None,
                    "incrementality_scalar": scalar,
                    "incremental_roas": round(roas * scalar, 4) if t["spend"] else None})
    return out


def missing_partitions(rows: list[dict], start: str, end: str) -> list[str]:
    """Backfill plan: dates in [start, end] with no rows at all."""
    present = {str(r["day"]) for r in rows}
    day, last, missing = date.fromisoformat(start), date.fromisoformat(end), []
    while day <= last:
        if day.isoformat() not in present:
            missing.append(day.isoformat())
        day += timedelta(days=1)
    return missing


def reconcile(rows: list[dict], aggregates: list[dict], tol: float = 0.01) -> dict:
    """Aggregated spend/revenue must reconcile back to the raw rows."""
    raw_spend = sum(float(r["spend"]) for r in rows)
    raw_revenue = sum(float(r["revenue"]) for r in rows)
    agg_spend = sum(a["spend"] for a in aggregates)
    agg_revenue = sum(a["revenue"] for a in aggregates)
    return {"ok": abs(raw_spend - agg_spend) <= tol
            and abs(raw_revenue - agg_revenue) <= tol,
            "spend_delta": round(raw_spend - agg_spend, 4),
            "revenue_delta": round(raw_revenue - agg_revenue, 4)}


# Governed semantic / metric layer: each metric defined once, by name.
METRIC_REGISTRY = {
    "roas": {"formula": "revenue / spend", "grain": "day x line_of_business x channel",
             "owner": "paid_marketing_measurement"},
    "incremental_roas": {"formula": "roas * incrementality_scalar[channel]",
                         "grain": "day x line_of_business x channel",
                         "owner": "paid_marketing_measurement"},
    "spend": {"formula": "sum(spend)", "grain": "day x line_of_business x channel",
              "owner": "paid_marketing_measurement"},
}


def query_metric(name: str, aggregates: list[dict]) -> list[dict]:
    """Answer a metric query only from the registry; unknown metrics refuse."""
    if name not in METRIC_REGISTRY:
        raise KeyError(f"ungoverned metric: {name}")
    return [{"line_of_business": a["line_of_business"], "channel": a["channel"],
             name: a[name]} for a in aggregates]


def release_gate(baseline: list[dict], candidate: list[dict],
                 max_roas_shift: float = 0.05) -> dict:
    """Ship a measurement change only if no ROAS moves beyond tolerance."""
    base = {(a["line_of_business"], a["channel"]): a["roas"] for a in baseline}
    shifts = []
    for a in candidate:
        key = (a["line_of_business"], a["channel"])
        if key in base and base[key] and a["roas"] is not None:
            shifts.append(abs(a["roas"] - base[key]) / base[key])
    worst = max(shifts) if shifts else 0.0
    return {"ship": worst <= max_roas_shift, "worst_relative_shift": round(worst, 4),
            "compared": len(shifts)}


def roas_measurement_report(seed: int = 42) -> dict:
    rows = synthetic_daily_rows(seed=seed)
    scalars = {"paid_search": 0.85, "paid_social": 0.70, "display": 0.45}
    aggregates = compute_roas(rows, scalars)
    return {"validation": validate_rows(rows), "aggregates": aggregates,
            "reconciliation": reconcile(rows, aggregates),
            "missing_partitions": missing_partitions(
                rows, rows[0]["day"], rows[-1]["day"]),
            "release_gate_vs_self": release_gate(aggregates, aggregates)}
