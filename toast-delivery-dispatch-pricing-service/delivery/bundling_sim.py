"""Pre-production order-bundling simulation (added Dec 13, 2026).

Role project update for Shipt Data Scientist-1 (R4371), Network Planning &
Strategic Insights: evaluate multi-order bundling / batching configurations
and hold-time SLAs on synthetic historical order distributions before any
real deployment, scoring the unit-economics trade-off in Cost Per Package
(CPP) and Deliveries Per Hour (DPH).

Model (all synthetic, seeded; no real Shipt/Target data):
- Orders arrive as a Poisson process at a store zone; each has a ready time,
  a drop-off distance and a promised delivery SLA.
- A bundling policy holds orders up to `hold_min` minutes (or until
  `max_bundle` orders are waiting), then dispatches one shopper/driver trip
  serving the whole bundle. Trip time = fixed pickup + per-stop time +
  travel; trip cost = fixed cost + per-minute cost.
- Metrics per policy: CPP (cost / orders), DPH (orders / shopper-hour),
  mean and p90 door-to-door time, SLA breach rate, mean bundle size.
- Monte Carlo: repeat the horizon across seeds and report mean +/- std and
  percentiles, so a policy win is not one lucky draw. `compare_policies`
  ranks policies and flags any that breach an SLA ceiling, because the
  cheapest CPP is worthless if it breaks the promise to the customer.
"""
from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass


@dataclass(frozen=True)
class BundlingPolicy:
    name: str
    hold_min: float = 0.0        # max minutes to wait for bundle partners
    max_bundle: int = 1          # dispatch immediately at this bundle size
    sla_min: float = 60.0        # promised door-to-door minutes

    def __post_init__(self):
        if self.hold_min < 0 or self.max_bundle < 1 or self.sla_min <= 0:
            raise ValueError("invalid bundling policy")


@dataclass(frozen=True)
class SimConfig:
    horizon_min: float = 480.0   # one 8-hour operating window
    arrival_rate_per_min: float = 0.35
    pickup_min: float = 8.0
    per_stop_min: float = 6.0
    travel_min_per_km: float = 2.5
    mean_distance_km: float = 3.0
    fixed_trip_cost: float = 4.0
    cost_per_min: float = 0.35


@dataclass
class _Order:
    ready_at: float
    distance_km: float


def _generate_orders(rng: random.Random, cfg: SimConfig) -> list[_Order]:
    orders, t = [], 0.0
    while True:
        t += rng.expovariate(cfg.arrival_rate_per_min)
        if t >= cfg.horizon_min:
            return orders
        orders.append(_Order(t, max(0.3, rng.expovariate(1.0 / cfg.mean_distance_km))))


def simulate(policy: BundlingPolicy, cfg: SimConfig | None = None,
             seed: int = 42) -> dict:
    """One seeded horizon under one policy. Pure and reproducible."""
    cfg = cfg or SimConfig()
    rng = random.Random(seed)
    orders = _generate_orders(rng, cfg)
    trips = 0
    total_cost = total_trip_min = 0.0
    door_times: list[float] = []
    bundle_sizes: list[int] = []
    i = 0
    while i < len(orders):
        first = orders[i]
        bundle = [first]
        j = i + 1
        # Hold the first order, collecting partners that arrive in the window.
        while (len(bundle) < policy.max_bundle and j < len(orders)
               and orders[j].ready_at - first.ready_at <= policy.hold_min):
            bundle.append(orders[j])
            j += 1
        dispatch_at = max(o.ready_at for o in bundle) if policy.hold_min else first.ready_at
        # Route: farthest drop sets travel; each extra stop adds its time.
        route_km = max(o.distance_km for o in bundle) + 0.6 * (len(bundle) - 1)
        trip_min = cfg.pickup_min + cfg.per_stop_min * len(bundle) \
            + cfg.travel_min_per_km * route_km
        trips += 1
        bundle_sizes.append(len(bundle))
        total_trip_min += trip_min
        total_cost += cfg.fixed_trip_cost + cfg.cost_per_min * trip_min
        for k, o in enumerate(bundle):
            delivered = dispatch_at + cfg.pickup_min \
                + cfg.per_stop_min * (k + 1) + cfg.travel_min_per_km * o.distance_km
            door_times.append(delivered - o.ready_at)
        i = j
    n = len(orders)
    if n == 0:
        return {"policy": policy.name, "orders": 0, "trips": 0, "cpp": 0.0,
                "dph": 0.0, "mean_door_min": 0.0, "p90_door_min": 0.0,
                "sla_breach_rate": 0.0, "mean_bundle": 0.0}
    door_times.sort()
    return {
        "policy": policy.name, "orders": n, "trips": trips,
        "cpp": round(total_cost / n, 4),
        "dph": round(n / (total_trip_min / 60.0), 4) if total_trip_min else 0.0,
        "mean_door_min": round(statistics.fmean(door_times), 3),
        "p90_door_min": round(door_times[min(n - 1, int(0.9 * n))], 3),
        "sla_breach_rate": round(sum(d > policy.sla_min for d in door_times) / n, 4),
        "mean_bundle": round(statistics.fmean(bundle_sizes), 3),
    }


def monte_carlo(policy: BundlingPolicy, cfg: SimConfig | None = None,
                replications: int = 30, base_seed: int = 42) -> dict:
    """Repeat across seeds; report CPP/DPH means, std and p10/p90 CPP."""
    if replications < 1:
        raise ValueError("replications must be >= 1")
    runs = [simulate(policy, cfg, seed=base_seed + r) for r in range(replications)]
    cpps = sorted(r["cpp"] for r in runs)
    return {
        "policy": policy.name, "replications": replications,
        "cpp_mean": round(statistics.fmean(cpps), 4),
        "cpp_std": round(statistics.pstdev(cpps), 4) if len(cpps) > 1 else 0.0,
        "cpp_p10": cpps[int(0.1 * (len(cpps) - 1))],
        "cpp_p90": cpps[math.ceil(0.9 * (len(cpps) - 1))],
        "dph_mean": round(statistics.fmean(r["dph"] for r in runs), 4),
        "sla_breach_rate_mean": round(
            statistics.fmean(r["sla_breach_rate"] for r in runs), 4),
        "mean_bundle_mean": round(statistics.fmean(r["mean_bundle"] for r in runs), 3),
    }


def compare_policies(policies: list[BundlingPolicy], cfg: SimConfig | None = None,
                     replications: int = 30, sla_ceiling: float = 0.05) -> dict:
    """Rank by CPP among policies inside the SLA ceiling; flag the rest.

    A policy that breaches the SLA ceiling is never recommended, however
    cheap: the recommendation is the lowest-CPP admissible policy, or None.
    """
    results = [monte_carlo(p, cfg, replications) for p in policies]
    for r in results:
        r["admissible"] = r["sla_breach_rate_mean"] <= sla_ceiling
    ranked = sorted(results, key=lambda r: (not r["admissible"], r["cpp_mean"]))
    admissible = [r for r in ranked if r["admissible"]]
    return {"ranked": ranked,
            "recommended": admissible[0]["policy"] if admissible else None,
            "sla_ceiling": sla_ceiling}
