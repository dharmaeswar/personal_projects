"""Star Ratings math: measure rates, cut-point stars, weighted overall rating.

Mirrors the public CMS shape at demo scale: each measure rate maps to 1-5
stars through cut points, the overall rating is a weighted mean of measure
stars and CAHPS composite stars, rounded to the nearest half star, and the
improvement measure compares the current overall rating with the prior year.
"""
from __future__ import annotations

from .data import CAHPS_WEIGHT, CUT_POINTS, MEASURE_WEIGHTS


def measure_rate(numerator: int, denominator: int) -> float:
    """Numerator / denominator; 0.0 when the denominator is empty."""
    if denominator <= 0:
        return 0.0
    return numerator / denominator


def star_for_rate(rate: float, cut_points: list[float], lower_better: bool = False) -> int:
    """Map a measure rate to 1-5 stars through cut points.

    Higher-is-better: stars = 1 + number of cut points the rate meets.
    Lower-is-better: the scale flips, so a rate below the first cut earns 5.
    """
    if lower_better:
        stars = 5
        for cut in cut_points:
            if rate > cut:
                stars -= 1
        return max(1, stars)
    stars = 1
    for cut in cut_points:
        if rate >= cut:
            stars += 1
    return min(5, stars)


def cahps_star(score_0_100: float) -> int:
    """Map a CAHPS top-box score (0-100) to 1-5 stars via fixed cut points."""
    return star_for_rate(score_0_100 / 100.0, [0.60, 0.70, 0.80, 0.90])


def round_half_star(value: float) -> float:
    """Round to the nearest half star (halves round up), clamped to 1-5."""
    import math

    return max(1.0, min(5.0, math.floor(value * 2 + 0.5) / 2))


def overall_stars(measure_stars: dict[str, int], cahps_stars: dict[str, int]) -> float:
    """Weighted mean of measure stars and CAHPS composite stars, half-star rounded."""
    total = 0.0
    weight = 0.0
    for mid, stars in measure_stars.items():
        w = MEASURE_WEIGHTS.get(mid, 1.0)
        total += stars * w
        weight += w
    for comp, stars in cahps_stars.items():
        total += stars * CAHPS_WEIGHT
        weight += CAHPS_WEIGHT
    if weight == 0:
        return 1.0
    return round_half_star(total / weight)


def plan_stars(plan: dict) -> dict:
    """Full star work-up for one synthetic plan: per-measure stars, CAHPS stars,
    overall rating, and the year-over-year improvement in half stars."""
    measure_stars = {}
    for mid, vals in plan["measures"].items():
        rate = measure_rate(vals["numerator"], vals["denominator"])
        # All demo measures are higher-is-better (a higher rate earns more stars).
        measure_stars[mid] = star_for_rate(rate, CUT_POINTS[mid])
    cahps_stars = {comp: cahps_star(score) for comp, score in plan["cahps"].items()}
    overall = overall_stars(measure_stars, cahps_stars)
    return {
        "contract": plan["contract"],
        "measure_stars": measure_stars,
        "cahps_stars": cahps_stars,
        "overall_stars": overall,
        "prior_year_stars": plan["prior_year_stars"],
        "improvement": round(overall - plan["prior_year_stars"], 1),
    }


def measure_rates(plan: dict) -> dict[str, float]:
    """Per-measure rates for one plan, as fractions."""
    return {
        mid: measure_rate(vals["numerator"], vals["denominator"])
        for mid, vals in plan["measures"].items()
    }
