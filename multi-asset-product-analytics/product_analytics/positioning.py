"""Competitive positioning: quartile ranks vs a peer universe.

Mirrors the Morningstar / eVestment style peer comparison in the JD:
each strategy's 3-year return is ranked against its asset-class peer
group and placed in a quartile (1 = top quartile).
"""

from __future__ import annotations


def percentile_rank(value, peers):
    """Share of peers at or below `value`, in percent (0-100)."""
    if not peers:
        return None
    at_or_below = sum(1 for p in peers if p <= value)
    return round(100.0 * at_or_below / len(peers), 1)


def quartile(percentile):
    """Quartile from a percentile rank: 1 is the top quartile."""
    if percentile is None:
        return None
    if percentile >= 75:
        return 1
    if percentile >= 50:
        return 2
    if percentile >= 25:
        return 3
    return 4


def position_strategy(strategy, peer_returns):
    """Quartile position of one strategy against its asset-class peers."""
    peers = peer_returns.get(strategy["asset_class"], [])
    pct = percentile_rank(strategy["ret_3y"], peers)
    return {
        "name": strategy["name"],
        "asset_class": strategy["asset_class"],
        "ret_3y": strategy["ret_3y"],
        "peer_median_3y": _median(peers),
        "percentile": pct,
        "quartile": quartile(pct),
        "peers": len(peers),
    }


def position_all(strategies, peer_returns):
    """Position every strategy; top quartile first."""
    positioned = [position_strategy(s, peer_returns) for s in strategies]
    return sorted(
        positioned,
        key=lambda r: (r["quartile"] is None, r["quartile"],
                       -(r["percentile"] or 0)),
    )


def _median(values):
    if not values:
        return None
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2:
        return ordered[mid]
    return round((ordered[mid - 1] + ordered[mid]) / 2.0, 2)
