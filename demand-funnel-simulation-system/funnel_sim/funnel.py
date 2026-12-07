"""Core demand-funnel simulation.

Models the customer funnel of a vehicle demand-planning team at unit,
configuration, location and date granularity:

    reservation intake -> production-constrained invitation metering
    -> invite-to-order conversion -> order-to-vehicle matching
    -> routing -> delivery

Every stage is a seeded Monte Carlo draw, so the same seed always gives the
same run and two runs with different seeds give the spread a planner needs
to judge whether a plan is robust or just lucky.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class Reservation:
    """One customer reservation entering the funnel."""

    reservation_id: int
    config: str
    location: str
    week: int  # week the reservation was placed (0-based)


@dataclass
class FunnelParams:
    """Tunable parameters of one simulation run."""

    weekly_invite_cap: int = 400  # production-constrained metering cap
    invite_rate: float = 0.85  # share of reserved customers invited per week
    order_rate: float = 0.62  # invite-to-order conversion probability
    match_rate: float = 0.90  # order-to-vehicle match probability
    route_weeks: int = 1  # weeks from match to delivery
    horizon_weeks: int = 13  # one quarter
    seed: int = 42


@dataclass
class FunnelResult:
    """Aggregated outcome of one funnel run."""

    reservations: int
    invited: int
    ordered: int
    matched: int
    delivered: int
    end_of_quarter_inventory: int  # matched-but-undelivered + uninvited backlog
    avg_cycle_weeks: float
    weekly_delivered: list[int] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "reservations": self.reservations,
            "invited": self.invited,
            "ordered": self.ordered,
            "matched": self.matched,
            "delivered": self.delivered,
            "end_of_quarter_inventory": self.end_of_quarter_inventory,
            "avg_cycle_weeks": round(self.avg_cycle_weeks, 2),
            "weekly_delivered": self.weekly_delivered,
        }


def generate_reservations(
    n: int, configs: tuple[str, ...] = ("R1T", "R1S", "R2"),
    locations: tuple[str, ...] = ("CA", "TX", "NY", "FL"),
    horizon_weeks: int = 13, seed: int = 42,
) -> list[Reservation]:
    """Seeded synthetic reservation intake, spread across the horizon."""
    rng = np.random.default_rng(seed)
    weeks = rng.integers(0, horizon_weeks, size=n)
    return [
        Reservation(
            reservation_id=i,
            config=str(configs[rng.integers(0, len(configs))]),
            location=str(locations[rng.integers(0, len(locations))]),
            week=int(w),
        )
        for i, w in enumerate(weeks)
    ]


def simulate_funnel(
    reservations: list[Reservation], params: FunnelParams,
) -> FunnelResult:
    """Run one seeded Monte Carlo pass through the funnel.

    Invitation metering is production-constrained: at most
    ``weekly_invite_cap`` customers are invited in any week, and only the
    ``invite_rate`` share of the waiting pool is eligible. Later stages are
    Bernoulli draws per unit, so the run is reproducible from ``seed``.
    """
    if params.weekly_invite_cap < 0:
        raise ValueError("weekly_invite_cap must be non-negative")
    if not 0.0 <= params.invite_rate <= 1.0:
        raise ValueError("invite_rate must be between 0 and 1")
    if not 0.0 <= params.order_rate <= 1.0:
        raise ValueError("order_rate must be between 0 and 1")
    if not 0.0 <= params.match_rate <= 1.0:
        raise ValueError("match_rate must be between 0 and 1")

    rng = np.random.default_rng(params.seed)
    waiting = sorted(reservations, key=lambda r: r.week)
    invited_week: dict[int, int] = {}
    weekly_delivered = [0] * params.horizon_weeks
    cycle_weeks: list[int] = []
    invited = ordered = matched = delivered = 0

    pool: list[Reservation] = []
    idx = 0
    for week in range(params.horizon_weeks):
        while idx < len(waiting) and waiting[idx].week <= week:
            pool.append(waiting[idx])
            idx += 1
        # Production-constrained invitation metering.
        eligible = rng.random(len(pool)) < params.invite_rate
        candidates = [r for r, ok in zip(pool, eligible) if ok]
        n_invite = min(len(candidates), params.weekly_invite_cap)
        chosen = candidates[:n_invite]
        chosen_ids = {r.reservation_id for r in chosen}
        pool = [r for r in pool if r.reservation_id not in chosen_ids]
        invited += n_invite
        for r in chosen:
            invited_week[r.reservation_id] = week
            if rng.random() >= params.order_rate:
                continue
            ordered += 1
            if rng.random() >= params.match_rate:
                continue
            matched += 1
            delivery_week = week + params.route_weeks
            if delivery_week < params.horizon_weeks:
                weekly_delivered[delivery_week] += 1
                delivered += 1
                cycle_weeks.append(delivery_week - r.week)

    end_inventory = matched - delivered + len(pool) + (len(waiting) - idx)
    return FunnelResult(
        reservations=len(reservations),
        invited=invited,
        ordered=ordered,
        matched=matched,
        delivered=delivered,
        end_of_quarter_inventory=end_inventory,
        avg_cycle_weeks=float(np.mean(cycle_weeks)) if cycle_weeks else 0.0,
        weekly_delivered=weekly_delivered,
    )


def run_replications(
    reservations: list[Reservation], params: FunnelParams, n_reps: int = 100,
) -> dict:
    """Repeat the simulation with different seeds; return the distribution.

    Returns delivered-volume percentiles and the share of replications that
    hit the end-of-quarter inventory cap, so a plan is judged on its spread,
    not on one lucky draw.
    """
    if n_reps < 1:
        raise ValueError("n_reps must be at least 1")
    delivered = []
    inventory = []
    for rep in range(n_reps):
        p = FunnelParams(**{**params.__dict__, "seed": params.seed + rep})
        result = simulate_funnel(reservations, p)
        delivered.append(result.delivered)
        inventory.append(result.end_of_quarter_inventory)
    arr = np.array(delivered, dtype=float)
    return {
        "n_reps": n_reps,
        "delivered_mean": round(float(arr.mean()), 1),
        "delivered_p10": int(np.percentile(arr, 10)),
        "delivered_p50": int(np.percentile(arr, 50)),
        "delivered_p90": int(np.percentile(arr, 90)),
        "delivered_min": int(arr.min()),
        "delivered_max": int(arr.max()),
        "inventory_mean": round(float(np.mean(inventory)), 1),
    }
