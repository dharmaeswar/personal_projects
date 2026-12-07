"""Agent-operable service layer.

The simulation is driven programmatically, not by editing code: a caller
passes a parameter dict and gets a machine-readable result dict back.
This is the layer an agent (or a front-end) uses to parameterize runs,
launch scenarios, and search the scenario space against an objective.
"""

from __future__ import annotations

import json

from .funnel import (
    FunnelParams,
    generate_reservations,
    run_replications,
    simulate_funnel,
)
from .optimize import search_scenarios
from .scenarios import Scenario, run_scenarios_parallel
from .validate import validate_against_realized

DEFAULT_N_RESERVATIONS = 5000


def run_scenario(params: dict | None = None, n_reservations: int = DEFAULT_N_RESERVATIONS,
                 seed: int = 42, n_reps: int = 50) -> dict:
    """Run one parameter set; returns a JSON-serializable result."""
    fp = FunnelParams(**(params or {}))
    fp.seed = seed
    reservations = generate_reservations(n_reservations, seed=seed)
    single = simulate_funnel(reservations, fp)
    dist = run_replications(reservations, fp, n_reps=n_reps)
    return {"params": fp.__dict__, "single_run": single.to_dict(),
            "replications": dist}


def run_many(scenarios: list[dict], n_reservations: int = DEFAULT_N_RESERVATIONS,
             seed: int = 42, max_workers: int = 4) -> list[dict]:
    """Run a list of named parameter sets in parallel."""
    parsed = [Scenario(name=s.get("name", f"scenario-{i}"),
                       params=s.get("params", {}),
                       n_reps=s.get("n_reps", 50))
              for i, s in enumerate(scenarios)]
    return run_scenarios_parallel(parsed, n_reservations=n_reservations,
                                  seed=seed, max_workers=max_workers)


def search(objective: str = "maximize delivered volume",
           inventory_cap: int = 800, n_reservations: int = DEFAULT_N_RESERVATIONS,
           seed: int = 42) -> dict:
    """Search the scenario space for plans matching the stated objective."""
    if objective not in ("maximize delivered volume",
                         "minimize end-of-quarter inventory exposure"):
        raise ValueError(f"unsupported objective: {objective}")
    cap = inventory_cap if objective == "maximize delivered volume" else 200
    found = search_scenarios(n_reservations=n_reservations, seed=seed,
                             inventory_cap=cap)
    return {"objective": objective, **found}


def validate_run(simulated_weekly: list[int], realized_weekly: list[int],
                 p10_weekly: list[int] | None = None,
                 p90_weekly: list[int] | None = None) -> dict:
    """Validate simulated weekly deliveries against realized outcomes."""
    return validate_against_realized(simulated_weekly, realized_weekly,
                                     p10_weekly, p90_weekly)


def to_json(result: dict) -> str:
    """Serialize a result dict for machine-readable output."""
    return json.dumps(result, indent=2, sort_keys=True)
