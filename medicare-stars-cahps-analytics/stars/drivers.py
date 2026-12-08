"""Root-cause drivers: which measures and CAHPS composites cost a plan stars.

For each measure/composite, the shortfall is (5 - stars) x weight: the
weighted stars left on the table. Ranking by shortfall says where an
improvement program buys the most overall rating, instead of chasing the
lowest raw rate.
"""
from __future__ import annotations

from .data import CAHPS_WEIGHT, MEASURE_WEIGHTS
from .measures import cahps_star, measure_rate, star_for_rate
from .data import CUT_POINTS


def measure_shortfalls(plan: dict) -> list[dict]:
    """Per-measure shortfall rows, ranked worst first."""
    rows = []
    for mid, vals in plan["measures"].items():
        rate = measure_rate(vals["numerator"], vals["denominator"])
        stars = star_for_rate(rate, CUT_POINTS[mid])
        w = MEASURE_WEIGHTS.get(mid, 1.0)
        rows.append(
            {
                "measure": mid,
                "rate_pct": round(100 * rate, 1),
                "stars": stars,
                "weight": w,
                "shortfall": round((5 - stars) * w, 1),
            }
        )
    rows.sort(key=lambda r: r["shortfall"], reverse=True)
    return rows


def cahps_shortfalls(plan: dict) -> list[dict]:
    """Per-composite shortfall rows, ranked worst first."""
    rows = []
    for comp, score in plan["cahps"].items():
        stars = cahps_star(score)
        rows.append(
            {
                "composite": comp,
                "score": score,
                "stars": stars,
                "weight": CAHPS_WEIGHT,
                "shortfall": round((5 - stars) * CAHPS_WEIGHT, 1),
            }
        )
    rows.sort(key=lambda r: r["shortfall"], reverse=True)
    return rows
