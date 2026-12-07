"""Monte Carlo investment-risk analysis: vary the key value drivers.

Each driver is drawn from a triangular distribution (min / most likely /
max), the standard choice for an Authorization Request when only a range
and a base case are known. The simulation is seeded, so every run is
reproducible. For each trial the full cash-flow series is rebuilt and NPV
and IRR are recorded, giving the range of returns the JD's Investment Risk
Analysis process asks for.
"""

from __future__ import annotations

import random

from .cashflows import ProjectCashFlows, irr, npv

# Driver ranges as (min, most likely, max), in the driver's own units.
DEFAULT_DRIVERS: dict[str, tuple[float, float, float]] = {
    "capex_total": (187.0, 220.0, 275.0),     # $mm, -15% / base / +25%
    "throughput": (19.2, 24.0, 26.4),        # kbpd, -20% / base / +10%
    "margin": (9.20, 11.50, 13.80),           # $/bbl, -20% / base / +20%
    "fixed_opex": (43.2, 48.0, 55.2),        # $mm/yr, -10% / base / +15%
    "discount_rate": (0.07, 0.09, 0.11),     # 7% / 9% / 11%
}


def triangular(rng: random.Random, low: float, mode: float,
               high: float) -> float:
    """One draw from a triangular distribution (stdlib-only)."""
    return rng.triangular(low, high, mode)


def simulate_returns(project: ProjectCashFlows, trials: int = 10_000,
                     seed: int = 20261207,
                     drivers: dict[str, tuple[float, float, float]] | None = None
                     ) -> list[dict[str, float]]:
    """Run the Monte Carlo simulation; one dict of results per trial."""
    drivers = DEFAULT_DRIVERS if drivers is None else drivers
    rng = random.Random(seed)
    results = []
    for _ in range(trials):
        draw = {name: triangular(rng, *rng_range)
                for name, rng_range in drivers.items()}
        flows = project.cashflows(
            throughput=draw["throughput"], margin=draw["margin"],
            fixed_opex=draw["fixed_opex"], capex_total=draw["capex_total"])
        project_npv = npv(flows, draw["discount_rate"])
        try:
            project_irr = irr(flows)
        except ValueError:
            project_irr = float("nan")
        results.append({"npv": project_npv, "irr": project_irr, **draw})
    return results


def _percentile(sorted_values: list[float], pct: float) -> float:
    """Linear-interpolation percentile of an already-sorted list."""
    if not sorted_values:
        raise ValueError("no values to summarize")
    rank = (len(sorted_values) - 1) * pct / 100.0
    lo, hi = int(rank), min(int(rank) + 1, len(sorted_values) - 1)
    frac = rank - lo
    return sorted_values[lo] * (1.0 - frac) + sorted_values[hi] * frac


def summarize_simulation(results: list[dict[str, float]]) -> dict[str, float]:
    """P10/P50/P90, mean and P(NPV > 0) for the simulated NPVs and IRRs."""
    npvs = sorted(r["npv"] for r in results)
    irrs = sorted(r["irr"] for r in results
                  if r["irr"] == r["irr"])  # drop NaN IRRs
    n = len(npvs)
    return {
        "trials": float(n),
        "npv_p10": _percentile(npvs, 10),
        "npv_p50": _percentile(npvs, 50),
        "npv_p90": _percentile(npvs, 90),
        "npv_mean": sum(npvs) / n,
        "p_npv_positive": sum(1 for v in npvs if v > 0) / n,
        "irr_p10": _percentile(irrs, 10),
        "irr_p50": _percentile(irrs, 50),
        "irr_p90": _percentile(irrs, 90),
        "irr_mean": sum(irrs) / len(irrs),
    }
