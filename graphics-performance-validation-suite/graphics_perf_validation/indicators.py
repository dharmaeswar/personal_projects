"""Indicator charts: current health and long-term trends.

Turns run statistics into the two artifacts a validation engineer
publishes: a health table (each workload/environment vs its frame-time
budget, pass/fail) and a trend series (p95 over successive runs, with a
least-squares slope), exported as JSON and CSV plus a small SVG line
chart so the trend is readable at a glance.
"""

import csv
import json
import os


def health_table(results, budget_ms=16.7):
    """Pass/fail per (workload, environment) against a frame-time budget.

    The default budget is 16.7 ms (60 fps). A cell passes when its mean
    frame time is within budget.
    """
    rows = []
    for key in sorted(results):
        stats = results[key]
        rows.append({"workload": stats["workload"], "environment": stats["environment"],
                     "mean_ms": round(stats["mean_ms"], 3), "p95_ms": round(stats["p95_ms"], 3),
                     "fps": round(stats["fps"], 1), "budget_ms": budget_ms,
                     "status": "PASS" if stats["mean_ms"] <= budget_ms else "FAIL"})
    return rows


def trend_slope(points):
    """Least-squares slope of p95 (ms) per run index over a trend series."""
    if len(points) < 2:
        return 0.0
    xs = list(range(len(points)))
    ys = [p["p95_ms"] for p in points]
    n = len(xs)
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    denom = sum((x - mean_x) ** 2 for x in xs)
    if denom == 0:
        return 0.0
    return sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / denom


def trend_direction(points):
    """Plain-words direction of a trend series from its slope."""
    slope = trend_slope(points)
    if slope > 0.05:
        return "worsening (+%.2f ms/run)" % slope
    if slope < -0.05:
        return "improving (%.2f ms/run)" % slope
    return "flat (%.2f ms/run)" % slope


def write_report(results, history, out_dir):
    """Write health.json, health.csv, trends.json and trend chart SVGs.

    ``history`` maps (workload, environment) to a list of past run dicts
    with a ``p95_ms`` key, oldest first; the current run is appended.
    """
    os.makedirs(out_dir, exist_ok=True)
    health = health_table(results)
    with open(os.path.join(out_dir, "health.json"), "w") as f:
        json.dump(health, f, indent=2)
    with open(os.path.join(out_dir, "health.csv"), "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(health[0].keys()))
        writer.writeheader()
        writer.writerows(health)

    trends = {}
    for key in sorted(results):
        stats = results[key]
        series = list(history.get(key, [])) + [{"p95_ms": round(stats["p95_ms"], 3)}]
        trends["%s|%s" % key] = {"points": series,
                                 "slope_ms_per_run": round(trend_slope(series), 3),
                                 "direction": trend_direction(series)}
    with open(os.path.join(out_dir, "trends.json"), "w") as f:
        json.dump(trends, f, indent=2)
    for label, trend in trends.items():
        write_svg(trend["points"], os.path.join(
            out_dir, "trend-%s.svg" % label.replace("|", "-")))
    return health, trends


def write_svg(points, path):
    """Render a minimal SVG line chart of p95 over run index."""
    values = [p["p95_ms"] for p in points]
    width, height, pad = 320, 160, 24
    lo, hi = min(values), max(values)
    span = (hi - lo) or 1.0
    xs = [pad + i * (width - 2 * pad) / max(1, len(values) - 1) for i in range(len(values))]
    ys = [height - pad - (v - lo) / span * (height - 2 * pad) for v in values]
    poly = " ".join("%.1f,%.1f" % (x, y) for x, y in zip(xs, ys))
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d">'
        '<rect width="100%%" height="100%%" fill="white"/>'
        '<text x="%d" y="16" font-size="12">p95 frame time (ms): %.2f - %.2f</text>'
        '<polyline points="%s" fill="none" stroke="black" stroke-width="2"/>'
        "</svg>" % (width, height, pad, lo, hi, poly)
    )
    with open(path, "w") as f:
        f.write(svg)
    return path
