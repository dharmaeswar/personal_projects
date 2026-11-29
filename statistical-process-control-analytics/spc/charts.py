"""Statistical Process Control (SPC) analytics for factory measurements.

Pure standard library. A measurement is one reading of a process
characteristic (for example wafer thickness in microns) taken from a
production lot. Readings are grouped into subgroups; from the subgroups
the module computes X-bar / R control-chart limits, applies the Western
Electric run rules, and estimates process capability (Cp / Cpk) against
specification limits.
"""

CONTROL_CHART_CONSTANTS = {
    # subgroup size n -> (A2, D3, D4)
    2: (1.880, 0.000, 3.267),
    3: (1.023, 0.000, 2.574),
    4: (0.729, 0.000, 2.282),
    5: (0.577, 0.000, 2.114),
    6: (0.483, 0.000, 2.004),
    7: (0.419, 0.076, 1.924),
    8: (0.373, 0.136, 1.864),
    9: (0.337, 0.184, 1.816),
    10: (0.308, 0.223, 1.777),
}


def subgroup_stats(subgroups):
    """Return per-subgroup (mean, range) for a list of equal-size subgroups.

    Each subgroup is a list of numbers. Raises ValueError on empty input,
    ragged subgroups, or a subgroup size without chart constants.
    """
    if not subgroups:
        raise ValueError("at least one subgroup is required")
    n = len(subgroups[0])
    if n not in CONTROL_CHART_CONSTANTS:
        raise ValueError(f"no control-chart constants for subgroup size {n}")
    stats = []
    for group in subgroups:
        if len(group) != n:
            raise ValueError("all subgroups must have the same size")
        stats.append((sum(group) / n, max(group) - min(group)))
    return stats


def control_limits(subgroups):
    """Compute X-bar and R chart centre lines and control limits.

    Returns a dict with xbar_bar, r_bar, xbar_ucl, xbar_lcl, r_ucl, r_lcl
    and the subgroup size n.
    """
    stats = subgroup_stats(subgroups)
    n = len(subgroups[0])
    a2, d3, d4 = CONTROL_CHART_CONSTANTS[n]
    xbar_bar = sum(mean for mean, _ in stats) / len(stats)
    r_bar = sum(rng for _, rng in stats) / len(stats)
    return {
        "n": n,
        "xbar_bar": xbar_bar,
        "r_bar": r_bar,
        "xbar_ucl": xbar_bar + a2 * r_bar,
        "xbar_lcl": xbar_bar - a2 * r_bar,
        "r_ucl": d4 * r_bar,
        "r_lcl": d3 * r_bar,
    }


def out_of_control_points(subgroups, limits):
    """Return subgroup indices whose X-bar or R value is outside limits."""
    stats = subgroup_stats(subgroups)
    flagged = []
    for i, (mean, rng) in enumerate(stats):
        if mean > limits["xbar_ucl"] or mean < limits["xbar_lcl"]:
            flagged.append((i, "xbar"))
        if rng > limits["r_ucl"] or rng < limits["r_lcl"]:
            flagged.append((i, "range"))
    return flagged
