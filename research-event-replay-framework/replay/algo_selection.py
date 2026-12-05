"""Broker-algo selection: compare execution algos and pick the cheapest.

Built for trading-decision-tools research: a trader choosing between
broker algos (TWAP, VWAP, participation / POV, implementation-shortfall)
wants one number per algo — expected total cost — on the same parent
order and the same replayed bars. Each algo is run through the agency
execution simulator, a square-root-law impact estimate is added, and
the algos are ranked by total expected cost. A crowd benchmark then
places the chosen execution among seeded peer executions, so a desk
can see whether its cost was typical or an outlier.

All bars, prices and peer costs are synthetic and seeded. Thresholds,
participation caps and volatility/ADV defaults are parameters, not
claims about any real market, broker or algo.
"""

from __future__ import annotations

import math
import random

from replay.execution import (
    market_impact_bps,
    simulate_execution,
    twap_schedule,
    vwap_schedule,
)

# Per-asset-class execution parameters. These are modelling choices for
# the synthetic bars, not measured market facts: equities trade in
# small clips against deep volume, FX in larger clips, bonds in wide
# clips against thin volume, futures somewhere in between.
ASSET_PROFILES: dict[str, dict[str, float]] = {
    "equity": {"participation_cap": 0.25, "volatility_bps": 120.0},
    "fx": {"participation_cap": 0.20, "volatility_bps": 60.0},
    "bond": {"participation_cap": 0.15, "volatility_bps": 40.0},
    "futures": {"participation_cap": 0.30, "volatility_bps": 150.0},
}

ALGOS = ("twap", "vwap", "pov", "is")


def pov_schedule(
    total_qty: int, bar_volumes: list[int], participation: float = 0.20
) -> list[int]:
    """Participation (POV) slices: a fixed share of each bar's volume.

    Each slice is capped at participation * bar volume; the leftover
    that the cap blocks is pushed to later bars, and any remainder
    still unplaced after the last bar is added to the final slice so
    the slices always sum to total_qty.
    """
    if total_qty <= 0:
        raise ValueError("total_qty must be positive")
    if not bar_volumes:
        raise ValueError("need at least one bar volume")
    if any(v < 0 for v in bar_volumes):
        raise ValueError("bar volumes must not be negative")
    if not 0 < participation <= 1.0:
        raise ValueError("participation must be in (0, 1]")
    slices = [min(int(v * participation), total_qty) for v in bar_volumes]
    placed = sum(slices)
    if placed > total_qty:
        # Trim the excess from the last slices first so the early
        # participation profile is preserved.
        excess = placed - total_qty
        for i in range(len(slices) - 1, -1, -1):
            take = min(slices[i], excess)
            slices[i] -= take
            excess -= take
            if excess == 0:
                break
        placed = total_qty
    i = 0
    while placed < total_qty and i < len(slices):
        # Push the unplaced remainder onto later bars, never above the
        # bar's own volume.
        room = bar_volumes[i] - slices[i]
        add = min(room, total_qty - placed)
        slices[i] += add
        placed += add
        i += 1
    if placed < total_qty:
        slices[-1] += total_qty - placed
    return slices


def is_schedule(total_qty: int, n_slices: int, decay: float = 0.5) -> list[int]:
    """Implementation-shortfall schedule: front-loaded, decaying slices.

    Trades more early, when the price is closest to the arrival price,
    so timing risk against arrival is smaller. Weights decay by
    (1 - decay) per slice; the rounding remainder goes to the first
    slice so the slices always sum to total_qty.
    """
    if total_qty <= 0:
        raise ValueError("total_qty must be positive")
    if n_slices < 1:
        raise ValueError("n_slices must be >= 1")
    if not 0 <= decay < 1:
        raise ValueError("decay must be in [0, 1)")
    weights = [(1.0 - decay) ** i for i in range(n_slices)]
    total_w = sum(weights)
    raw = [total_qty * w / total_w for w in weights]
    slices = [int(math.floor(r)) for r in raw]
    slices[0] += total_qty - sum(slices)
    return slices


def _slices_for(algo: str, bars: list[dict], total_qty: int) -> list[int]:
    volumes = [b["volume"] for b in bars]
    if algo == "twap":
        return twap_schedule(total_qty, len(bars))
    if algo == "vwap":
        return vwap_schedule(total_qty, volumes)
    if algo == "pov":
        return pov_schedule(total_qty, volumes)
    if algo == "is":
        return is_schedule(total_qty, len(bars))
    raise ValueError(f"unknown algo: {algo!r}")


def compare_algos(
    bars: list[dict],
    total_qty: int,
    side: str,
    avg_daily_volume: int,
    volatility_bps: float,
    algos: tuple[str, ...] = ALGOS,
    asset_class: str = "equity",
) -> dict:
    """Run every algo on the same order and bars, rank by total cost.

    Total expected cost for an algo is its realised implementation
    shortfall plus the square-root-law impact estimate, both in bps.
    The participation cap comes from the asset-class profile. The
    recommendation is the lowest-cost algo; ties break in the order
    the algos were listed, so the result is deterministic.
    """
    if asset_class not in ASSET_PROFILES:
        raise ValueError(f"unknown asset class: {asset_class!r}")
    if not algos:
        raise ValueError("need at least one algo")
    for algo in algos:
        if algo not in ALGOS:
            raise ValueError(f"unknown algo: {algo!r}")
    cap = ASSET_PROFILES[asset_class]["participation_cap"]
    results: list[dict] = []
    for algo in algos:
        slices = _slices_for(algo, bars, total_qty)
        sim = simulate_execution(
            bars, total_qty, side, slices=slices, participation_cap=cap
        )
        impact = market_impact_bps(total_qty, avg_daily_volume, volatility_bps)
        shortfall = sim["implementation_shortfall_bps"]
        total_cost = None if shortfall is None else shortfall + impact
        results.append({
            "algo": algo,
            "slices": slices,
            "filled_qty": sim["filled_qty"],
            "fill_rate": sim["fill_rate"],
            "avg_fill_price": sim["avg_fill_price"],
            "implementation_shortfall_bps": shortfall,
            "vwap_slippage_bps": sim["vwap_slippage_bps"],
            "estimated_impact_bps": impact,
            "total_expected_cost_bps": total_cost,
        })
    ranked = sorted(
        results,
        key=lambda r: (
            r["total_expected_cost_bps"] is None,
            r["total_expected_cost_bps"],
        ),
    )
    return {
        "side": side,
        "total_qty": total_qty,
        "asset_class": asset_class,
        "results": results,
        "ranking": [r["algo"] for r in ranked],
        "recommended_algo": ranked[0]["algo"],
    }


def seeded_peer_costs(
    n: int, seed: int, mean_bps: float = 15.0, sd_bps: float = 8.0
) -> list[float]:
    """Deterministic peer execution costs, for crowd benchmarking.

    A seeded normal draw, floored at 0.5 bps so no peer is free. The
    peers are synthetic stand-ins for a crowd of comparable executions,
    not data from any real desk.
    """
    if n < 1:
        raise ValueError("n must be >= 1")
    if sd_bps < 0:
        raise ValueError("sd_bps must not be negative")
    rng = random.Random(seed)
    return [max(0.5, rng.gauss(mean_bps, sd_bps)) for _ in range(n)]


def crowd_percentile(cost_bps: float, peer_costs_bps: list[float]) -> float:
    """Percentile of an execution's cost within a crowd of peers.

    The share of peers whose cost was higher than ours — 100 means
    cheaper than every peer, 0 means more expensive than every peer.
    A lower cost is always better, so a higher percentile is better.
    """
    if not peer_costs_bps:
        raise ValueError("need at least one peer cost")
    better = sum(1 for p in peer_costs_bps if p > cost_bps)
    return 100.0 * better / len(peer_costs_bps)
