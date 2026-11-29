"""Autoscaler: how many compute units a project needs.

A stateless serverless project separates compute from storage and
scales with demand. The rule here is deliberately simple and
testable: each compute unit serves a target number of requests per
second, so the desired unit count is demand divided by that target,
rounded up, then clamped to the project's min / max bounds.
"""
from __future__ import annotations

import math


def desired_units(
    requests_per_second: float,
    target_rps_per_unit: float = 100.0,
    min_units: int = 1,
    max_units: int = 32,
) -> int:
    """Compute units needed for observed demand, clamped to [min, max]."""
    if requests_per_second < 0:
        raise ValueError("requests_per_second must not be negative")
    if target_rps_per_unit <= 0:
        raise ValueError("target_rps_per_unit must be positive")
    if min_units < 1 or max_units < min_units:
        raise ValueError("invalid unit bounds")
    needed = math.ceil(requests_per_second / target_rps_per_unit)
    return max(min_units, min(needed, max_units))


def scale_decision(
    current_units: int,
    requests_per_second: float,
    target_rps_per_unit: float = 100.0,
    min_units: int = 1,
    max_units: int = 32,
) -> str:
    """Return 'scale_up', 'scale_down', or 'hold' for current demand."""
    wanted = desired_units(
        requests_per_second, target_rps_per_unit, min_units, max_units
    )
    if wanted > current_units:
        return "scale_up"
    if wanted < current_units:
        return "scale_down"
    return "hold"
