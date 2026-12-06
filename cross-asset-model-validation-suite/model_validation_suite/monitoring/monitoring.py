"""Ongoing monitoring of quantitative models in production.

Validation proves a model is correct on the day it ships; monitoring proves
it stays correct. This module compares a model's *current* outputs against
the *baseline* outputs recorded at validation time and flags drift before
it reaches pricing or risk numbers:

* **Population Stability Index (PSI)** — the standard drift score for a
  distribution of model outputs: below 0.10 the population is stable,
  0.10–0.25 is a warning, above 0.25 the model needs review.
* **Two-sample Kolmogorov–Smirnov statistic** — the largest gap between
  the baseline and current empirical distributions, a second, scale-free
  view of the same drift.
* **Drift check** — combines PSI and KS into one pass / warn / breach
  verdict per model, with the thresholds a validation team would set.
* **Monitoring report** — a plain-dict summary (counts + breaches) ready
  for a JSON report or a dashboard row.

All data used here is synthetic and seeded. Nothing in this module
describes a real Vanguard model, portfolio, or production number.
"""

from __future__ import annotations

import math
import statistics

PSI_WARN = 0.10
PSI_BREACH = 0.25
KS_WARN = 0.10
KS_BREACH = 0.20


def _quantile_edges(expected: list[float], bins: int) -> list[float]:
    """Decile-style bin edges from the baseline distribution."""
    ordered = sorted(expected)
    n = len(ordered)
    edges: list[float] = []
    for i in range(1, bins):
        pos = i * (n - 1) / bins
        lo = int(math.floor(pos))
        hi = min(lo + 1, n - 1)
        edges.append(ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo))
    return edges


def _proportions(values: list[float], edges: list[float]) -> list[float]:
    """Share of values falling in each bin defined by ``edges``."""
    counts = [0] * (len(edges) + 1)
    for value in values:
        idx = 0
        while idx < len(edges) and value > edges[idx]:
            idx += 1
        counts[idx] += 1
    total = len(values)
    return [c / total for c in counts]


def population_stability_index(
    expected: list[float],
    actual: list[float],
    bins: int = 10,
    edges: list[float] | None = None,
    epsilon: float = 1e-4,
) -> float:
    """PSI between a baseline (``expected``) and a current (``actual``) sample.

    Pass explicit ``edges`` to pin the bins (used by the tests); otherwise
    the bins are the deciles of the baseline distribution. PSI is 0 when
    the two distributions match and grows as they diverge.
    """
    if not expected or not actual:
        raise ValueError("PSI needs non-empty baseline and current samples")
    if edges is None:
        edges = _quantile_edges(expected, bins)
    expected_share = _proportions(expected, edges)
    actual_share = _proportions(actual, edges)
    psi = 0.0
    for exp_p, act_p in zip(expected_share, actual_share):
        exp_p = max(exp_p, epsilon)
        act_p = max(act_p, epsilon)
        psi += (act_p - exp_p) * math.log(act_p / exp_p)
    return psi


def ks_statistic(sample_a: list[float], sample_b: list[float]) -> float:
    """Two-sample Kolmogorov–Smirnov statistic (max ECDF gap, 0 to 1)."""
    if not sample_a or not sample_b:
        raise ValueError("KS needs two non-empty samples")
    a = sorted(sample_a)
    b = sorted(sample_b)
    points = sorted(set(a) | set(b))
    worst = 0.0
    for point in points:
        cdf_a = sum(1 for x in a if x <= point) / len(a)
        cdf_b = sum(1 for x in b if x <= point) / len(b)
        worst = max(worst, abs(cdf_a - cdf_b))
    return worst


def drift_check(
    baseline: list[float],
    current: list[float],
    psi_warn: float = PSI_WARN,
    psi_breach: float = PSI_BREACH,
    ks_warn: float = KS_WARN,
    ks_breach: float = KS_BREACH,
) -> dict:
    """One drift verdict for a single model's outputs.

    Returns ``{"psi": ..., "ks": ..., "status": "pass" | "warn" | "breach"}``.
    A breach on either measure breaches the check; a warning on either
    measure warns it.
    """
    psi = population_stability_index(baseline, current)
    ks = ks_statistic(baseline, current)
    if psi >= psi_breach or ks >= ks_breach:
        status = "breach"
    elif psi >= psi_warn or ks >= ks_warn:
        status = "warn"
    else:
        status = "pass"
    return {"psi": round(psi, 4), "ks": round(ks, 4), "status": status}


def monitor_models(
    baseline_outputs: dict[str, list[float]],
    current_outputs: dict[str, list[float]],
) -> dict[str, dict]:
    """Drift verdicts for every model present in both samples."""
    results: dict[str, dict] = {}
    for name, baseline in baseline_outputs.items():
        if name in current_outputs:
            results[name] = drift_check(baseline, current_outputs[name])
    return results


def monitoring_report(results: dict[str, dict]) -> dict:
    """Summary of a monitoring run: counts by status plus the breaches."""
    summary = {"models": len(results), "pass": 0, "warn": 0, "breach": 0,
               "breaches": []}
    for name, verdict in results.items():
        summary[verdict["status"]] += 1
        if verdict["status"] == "breach":
            summary["breaches"].append(
                {"model": name, "psi": verdict["psi"], "ks": verdict["ks"]})
    return summary


def baseline_mean(values: list[float]) -> float:
    """Mean of a baseline sample (used by the demo to show the shift)."""
    return statistics.mean(values)
