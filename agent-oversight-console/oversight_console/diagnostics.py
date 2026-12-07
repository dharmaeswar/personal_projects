"""Stall diagnostics: find why the agent gets stuck, and whether a fix helped.

The console aggregates stall reasons across runs so the team can see the
main failure mode, then compares success rates before and after a fix to
measure whether the fix actually worked.
"""

from __future__ import annotations

from collections import Counter


def aggregate_stalls(tasks: list) -> dict:
    """Count stalls by reason across tasks; return counts and the top reason."""
    counts = Counter()
    stalled_tasks = 0
    for task in tasks:
        stalled = [s for s in task["steps"] if s["status"] == "stalled"]
        if stalled:
            stalled_tasks += 1
        for step in stalled:
            counts[step["stall_reason"]] += 1
    total = sum(counts.values())
    return {
        "tasks": len(tasks),
        "stalled_tasks": stalled_tasks,
        "total_stalls": total,
        "stalls_by_reason": dict(counts),
        "top_reason": counts.most_common(1)[0][0] if counts else None,
        "top_reason_share": round(counts.most_common(1)[0][1] / total, 3)
        if total else 0.0,
    }


def success_rate(tasks: list) -> float:
    """Fraction of tasks that completed."""
    if not tasks:
        return 0.0
    done = sum(1 for t in tasks if t["status"] == "done")
    return round(done / len(tasks), 3)


def compare_runs(before: list, after: list) -> dict:
    """Compare success rates before and after a fix; report the improvement."""
    before_rate = success_rate(before)
    after_rate = success_rate(after)
    return {
        "tasks_before": len(before),
        "tasks_after": len(after),
        "success_rate_before": before_rate,
        "success_rate_after": after_rate,
        "improvement_points": round(after_rate - before_rate, 3),
        "improved": after_rate > before_rate,
        "top_stall_before": aggregate_stalls(before)["top_reason"],
        "top_stall_after": aggregate_stalls(after)["top_reason"],
    }
