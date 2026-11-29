"""Process capability against specification limits.

Cp measures potential capability (spec width over 6 sigma), Cpk measures
actual capability allowing for the process mean being off-centre. Pp/Ppk
use the overall (long-term) standard deviation instead of the within-
subgroup estimate. All functions take a flat list of measurements plus
the lower and upper specification limits.
"""

import statistics


def _within_sigma(subgroups):
    """Within-subgroup sigma estimate: R-bar / d2, d2 from subgroup size."""
    d2 = {2: 1.128, 3: 1.693, 4: 2.059, 5: 2.326,
          6: 2.534, 7: 2.704, 8: 2.847, 9: 2.970, 10: 3.078}
    n = len(subgroups[0])
    if n not in d2:
        raise ValueError(f"no d2 constant for subgroup size {n}")
    r_bar = sum(max(g) - min(g) for g in subgroups) / len(subgroups)
    return r_bar / d2[n]


def capability(values, lsl, usl, subgroups=None):
    """Return Cp, Cpk, Pp, Ppk, mean and both sigma estimates.

    With subgroups given, the within-subgroup sigma comes from R-bar/d2;
    otherwise it falls back to the overall standard deviation, so Cp
    equals Pp in that case.
    """
    if usl <= lsl:
        raise ValueError("USL must be greater than LSL")
    if len(values) < 2:
        raise ValueError("at least two measurements are required")
    mean = statistics.fmean(values)
    overall_sigma = statistics.stdev(values)
    within_sigma = _within_sigma(subgroups) if subgroups else overall_sigma
    if within_sigma <= 0 or overall_sigma <= 0:
        raise ValueError("sigma must be positive")
    cp = (usl - lsl) / (6 * within_sigma)
    cpu = (usl - mean) / (3 * within_sigma)
    cpl = (mean - lsl) / (3 * within_sigma)
    pp = (usl - lsl) / (6 * overall_sigma)
    ppu = (usl - mean) / (3 * overall_sigma)
    ppl = (mean - lsl) / (3 * overall_sigma)
    return {
        "mean": mean,
        "within_sigma": within_sigma,
        "overall_sigma": overall_sigma,
        "cp": cp,
        "cpk": min(cpu, cpl),
        "pp": pp,
        "ppk": min(ppu, ppl),
    }
