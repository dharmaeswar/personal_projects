"""Scenario orchestration: run hundreds of scenarios in parallel.

A scenario is one named parameter set. The runner executes them in a
process pool so a planner can compare metering rates, conversion uplifts
and routing assumptions side by side, and every result is a plain dict so
an agent (or a person) can drive runs without reading code.
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field

from .funnel import FunnelParams, generate_reservations, run_replications


@dataclass
class Scenario:
    """One named parameter set to evaluate."""

    name: str
    params: dict = field(default_factory=dict)
    n_reps: int = 50


def _run_one(args) -> dict:
    """Module-level worker (picklable) for the process pool."""
    scenario, n_reservations, seed = args
    reservations = generate_reservations(n_reservations, seed=seed)
    params = FunnelParams(**scenario.params)
    dist = run_replications(reservations, params, n_reps=scenario.n_reps)
    return {"scenario": scenario.name, "params": scenario.params, **dist}


def run_scenarios_parallel(
    scenarios: list[Scenario], n_reservations: int = 5000,
    seed: int = 42, max_workers: int = 4,
) -> list[dict]:
    """Execute scenarios in parallel; results come back in input order."""
    if not scenarios:
        return []
    args = [(s, n_reservations, seed) for s in scenarios]
    with ProcessPoolExecutor(max_workers=max_workers) as pool:
        return list(pool.map(_run_one, args))


def rank_scenarios(results: list[dict], key: str = "delivered_mean") -> list[dict]:
    """Rank scenario results best-first on the chosen metric."""
    return sorted(results, key=lambda r: r[key], reverse=True)
