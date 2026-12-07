"""Solver-driven scenario search.

A planner states an objective ("maximize delivered volume", "minimize
end-of-quarter inventory exposure", "hold a target mix") and the search
finds the metering / conversion settings worth pursuing, instead of a
person hand-tuning one scenario at a time. The search is a
differential-evolution run over the invitation-metering cap and the
invite rate, with an inventory-exposure penalty so the solver cannot win
by flooding the quarter with undelivered vehicles.
"""

from __future__ import annotations

import numpy as np
from scipy.optimize import differential_evolution

from .funnel import FunnelParams, generate_reservations, simulate_funnel


def _objective(x, reservations, base, inventory_cap, seed):
    cap, invite_rate = int(round(x[0])), float(x[1])
    params = FunnelParams(**{**base.__dict__, "weekly_invite_cap": cap,
                             "invite_rate": invite_rate, "seed": seed})
    result = simulate_funnel(reservations, params)
    # Maximize delivered volume; penalize inventory exposure over the cap.
    over = max(0, result.end_of_quarter_inventory - inventory_cap)
    return -(result.delivered - 2.0 * over)


def search_scenarios(
    n_reservations: int = 5000, seed: int = 42,
    inventory_cap: int = 800,
    cap_bounds: tuple[int, int] = (100, 900),
    invite_bounds: tuple[float, float] = (0.5, 1.0),
    base: FunnelParams | None = None,
    de_seed: int = 7, maxiter: int = 12, popsize: int = 8,
) -> dict:
    """Search metering settings for the best delivered volume under the cap.

    Returns the best settings, the delivered volume and inventory exposure
    they produce, and whether the exposure cap was respected.
    """
    reservations = generate_reservations(n_reservations, seed=seed)
    base = base or FunnelParams(seed=seed)
    result = differential_evolution(
        _objective,
        bounds=[cap_bounds, invite_bounds],
        args=(reservations, base, inventory_cap, seed),
        seed=de_seed, maxiter=maxiter, popsize=popsize, polish=True,
    )
    best_cap, best_invite = int(round(result.x[0])), float(result.x[1])
    params = FunnelParams(**{**base.__dict__, "weekly_invite_cap": best_cap,
                             "invite_rate": best_invite, "seed": seed})
    outcome = simulate_funnel(reservations, params)
    return {
        "best_weekly_invite_cap": best_cap,
        "best_invite_rate": round(best_invite, 3),
        "delivered": outcome.delivered,
        "end_of_quarter_inventory": outcome.end_of_quarter_inventory,
        "inventory_cap": inventory_cap,
        "within_cap": outcome.end_of_quarter_inventory <= inventory_cap,
        "objective_value": round(float(-result.fun), 1),
    }
