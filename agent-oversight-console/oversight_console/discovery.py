"""Risk discovery for agent activity: find what current monitoring misses.

The console's existing monitoring only flags steps that stall. A step that
completes only after a retry, or that burns unusual latency and tokens, is a
weak warning signal: the agent nearly failed, and the next run may not
recover. This module treats those near-misses as the signal to discover,
ranks them, and estimates how widespread each one is.

Method (mirrors the Risk Discovery Analyst workflow):
  1. Near-misses — completed steps that needed a retry. Monitoring never
     flags them, so they are the patterns the current approach misses.
  2. Weak signals — near-miss rates grouped by (tool, stall reason),
     scored against the overall near-miss rate with a z-score, so a
     reviewer can check whether a cluster is real or noise.
  3. Scale estimate — a random sample of the steps monitoring cleared
     (completed steps) is reviewed for the signal; a Wilson interval on
     the sample rate gives an estimated total count in the population.
  4. Early warning — near-miss rates across ordered windows of runs,
     with a least-squares trend slope and a one-window forecast, so a
     rising signal is caught before it becomes a stall.
  5. Discovery report — the findings ranked by estimated scale, with a
     plain recommendation: investigate, monitor, or no action.

All data is seeded and deterministic. No real model, tool, or user data.
"""

from __future__ import annotations

import math
import random

from oversight_console.oversight import wilson_interval


def _all_steps(tasks: list) -> list:
    """Flatten tasks into (task_id, template, step) rows."""
    rows = []
    for task in tasks:
        for step in task["steps"]:
            rows.append((task["task_id"], task.get("template", ""), step))
    return rows


def near_misses(tasks: list) -> list:
    """Completed steps that only finished after a retry.

    Monitoring flags stalled steps; these completed, so monitoring never
    sees them — yet each one is a failure the agent barely avoided.
    """
    found = []
    for task_id, template, step in _all_steps(tasks):
        if step["status"] == "done" and step.get("retried"):
            found.append({
                "task_id": task_id,
                "template": template,
                "step": step["name"],
                "tool": step["tool"],
                "stall_reason": step.get("near_miss_reason"),
                "latency_s": step["latency_s"],
                "tokens": step["tokens"],
            })
    return found


def weak_signals(tasks: list, min_count: int = 2) -> list:
    """Rank (tool, stall reason) near-miss clusters against the baseline.

    The baseline is the overall near-miss rate across completed steps.
    Each cluster gets its own rate and a z-score against that baseline,
    so a cluster is flagged only when it stands out from the background.
    """
    rows = _all_steps(tasks)
    completed = [r for r in rows if r[2]["status"] == "done"]
    if not completed:
        return []
    misses = near_misses(tasks)
    baseline = len(misses) / len(completed)
    clusters: dict = {}
    for miss in misses:
        key = (miss["tool"], miss["stall_reason"])
        clusters.setdefault(key, []).append(miss)
    signals = []
    for (tool, reason), members in clusters.items():
        n_tool = sum(1 for r in completed if r[2]["tool"] == tool)
        rate = len(members) / n_tool if n_tool else 0.0
        var = baseline * (1 - baseline) / n_tool if n_tool else 0.0
        z = (rate - baseline) / math.sqrt(var) if var > 0 else 0.0
        signals.append({
            "tool": tool,
            "stall_reason": reason,
            "near_miss_count": len(members),
            "completed_steps_for_tool": n_tool,
            "near_miss_rate": round(rate, 3),
            "baseline_rate": round(baseline, 3),
            "z_score": round(z, 2),
            # Flagged when the cluster stands out: a z-score at or above 1,
            # or a rate at least 25% above the baseline with enough cases
            # to trust. Either bar alone is weak on small samples, so both
            # need the minimum count.
            "flagged": len(members) >= min_count and (
                z >= 1.0 or rate >= 1.25 * baseline),
        })
    signals.sort(key=lambda s: (-s["near_miss_count"], -s["z_score"]))
    return signals


def estimate_scale(tasks: list, signal_key: tuple, sample_rate: float = 0.5,
                   seed: int = 0) -> dict:
    """Estimate how widespread one weak signal is, from a random sample.

    ``signal_key`` is a (tool, stall_reason) pair. The population is the
    steps monitoring cleared (completed steps); the sample is drawn at
    random, the way a reviewer would spot-check unflagged activity. A
    Wilson interval on the sampled rate bounds the estimated total count.
    """
    rows = _all_steps(tasks)
    cleared = [r for r in rows if r[2]["status"] == "done"]
    rng = random.Random(seed)
    sampled = [r for r in cleared if rng.random() < sample_rate]
    tool, reason = signal_key
    found = sum(
        1 for _, _, s in sampled
        if s["tool"] == tool and s.get("retried") and s.get("near_miss_reason") == reason
    )
    low, high = wilson_interval(found, len(sampled))
    return {
        "tool": tool,
        "stall_reason": reason,
        "population_cleared_steps": len(cleared),
        "sampled_steps": len(sampled),
        "signal_in_sample": found,
        "sampled_rate": round(found / len(sampled), 3) if sampled else 0.0,
        "estimated_rate_ci": [low, high],
        "estimated_total_low": math.floor(low * len(cleared)),
        "estimated_total_high": math.ceil(high * len(cleared)),
    }


def early_warning(windows: list, min_windows: int = 3) -> dict:
    """Track the near-miss rate across ordered windows of runs.

    ``windows`` is a list of (label, tasks) pairs in time order. Fits a
    least-squares slope to the per-window near-miss rate and forecasts
    the next window, so a rising signal is visible before stalls rise.
    """
    rates = []
    for label, tasks in windows:
        rows = _all_steps(tasks)
        completed = [r for r in rows if r[2]["status"] == "done"]
        misses = [r for r in rows
                  if r[2]["status"] == "done" and r[2].get("retried")]
        rate = len(misses) / len(completed) if completed else 0.0
        rates.append((label, round(rate, 3), len(completed), len(misses)))
    n = len(rates)
    if n < min_windows:
        return {"windows": rates, "slope_per_window": 0.0,
                "forecast_next_window": rates[-1][1] if rates else 0.0,
                "emerging": False,
                "reason": "fewer than 3 windows — not enough history"}
    xs = list(range(n))
    ys = [r[1] for r in rates]
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    denom = sum((x - mean_x) ** 2 for x in xs)
    slope = (sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / denom
             if denom else 0.0)
    forecast = mean_y + slope * (n - mean_x)
    first, last = ys[0], ys[-1]
    emerging = slope > 0.005 and last >= 1.5 * first and last > first
    return {
        "windows": rates,
        "slope_per_window": round(slope, 4),
        "forecast_next_window": round(max(0.0, forecast), 3),
        "emerging": emerging,
        "reason": ("near-miss rate rising across windows — investigate "
                   "before stalls follow" if emerging else
                   "no rising near-miss trend"),
    }


def discovery_report(tasks: list, sample_rate: float = 0.5,
                     seed: int = 0) -> dict:
    """Rank the weak signals by estimated scale, with a recommendation.

    Recommendation: "investigate" when a flagged signal's estimated total
    is at least 5 and its interval excludes zero; "monitor" when a signal
    is flagged but small; otherwise "no action".
    """
    rows = _all_steps(tasks)
    stalled = sum(1 for _, _, s in rows if s["status"] == "stalled")
    misses = near_misses(tasks)
    signals = weak_signals(tasks)
    findings = []
    for signal in signals:
        if not signal["flagged"]:
            continue
        scale = estimate_scale(
            tasks, (signal["tool"], signal["stall_reason"]),
            sample_rate=sample_rate, seed=seed)
        if scale["estimated_total_low"] >= 5:
            recommendation = "investigate"
        else:
            recommendation = "monitor"
        findings.append({
            "tool": signal["tool"],
            "stall_reason": signal["stall_reason"],
            "near_miss_count": signal["near_miss_count"],
            "z_score": signal["z_score"],
            "estimated_total": [scale["estimated_total_low"],
                                scale["estimated_total_high"]],
            "recommendation": recommendation,
        })
    findings.sort(key=lambda f: -f["estimated_total"][1])
    # Monitoring gap: the headline comparison. Monitoring flags stalled
    # steps only; when near-misses dwarf flagged stalls, most
    # failure-adjacent activity is invisible to the current approach.
    # The count here is exact (every step was examined), not estimated.
    failure_adjacent = stalled + len(misses)
    monitoring_gap = {
        "flagged_stalls": stalled,
        "near_misses_missed": len(misses),
        "monitoring_coverage_pct": round(
            100 * stalled / failure_adjacent, 1) if failure_adjacent else 0.0,
        "recommendation": ("investigate — monitoring misses most "
                           "failure-adjacent steps"
                           if len(misses) >= 5 * max(stalled, 1)
                           else "monitor"),
    }
    return {
        "steps_total": len(rows),
        "steps_monitored_flagged": stalled,
        "near_misses_monitoring_missed": len(misses),
        "missed_share_of_steps": round(len(misses) / len(rows), 3)
        if rows else 0.0,
        "weak_signals": signals,
        "findings": findings,
        "monitoring_gap": monitoring_gap,
        "top_finding": findings[0] if findings else monitoring_gap,
    }
