"""Latency and throughput metrics for a completed load-test run.

Pure functions over a list of per-request samples. A sample is a dict with
``latency_ms`` (float), ``status`` (int HTTP status, 0 when the request never
completed) and ``ok`` (bool). No I/O, no network, no wall clock — every number
here is computed from the samples the runner recorded.
"""

import math


def percentile(sorted_values, pct):
    """Nearest-rank percentile of an already-sorted list; None when empty."""
    if not sorted_values:
        return None
    if pct <= 0:
        return sorted_values[0]
    if pct >= 100:
        return sorted_values[-1]
    rank = math.ceil(pct / 100.0 * len(sorted_values))
    return sorted_values[max(0, rank - 1)]


def summarize(samples, duration_s):
    """Aggregate one run into the numbers a performance report needs.

    Returns a dict with request counts, latency percentiles (p50/p90/p95/p99),
    throughput, error rate, status-code breakdown and a latency histogram.
    """
    total = len(samples)
    latencies = sorted(s["latency_ms"] for s in samples if s["ok"])
    errors = sum(1 for s in samples if not s["ok"])
    status_counts = {}
    for s in samples:
        status_counts[s["status"]] = status_counts.get(s["status"], 0) + 1

    histogram = {"<100ms": 0, "100-250ms": 0, "250-500ms": 0,
                 "500ms-1s": 0, "1-2s": 0, ">2s": 0}
    for ms in latencies:
        if ms < 100:
            histogram["<100ms"] += 1
        elif ms < 250:
            histogram["100-250ms"] += 1
        elif ms < 500:
            histogram["250-500ms"] += 1
        elif ms < 1000:
            histogram["500ms-1s"] += 1
        elif ms < 2000:
            histogram["1-2s"] += 1
        else:
            histogram[">2s"] += 1

    return {
        "total_requests": total,
        "successful_requests": total - errors,
        "failed_requests": errors,
        "error_rate_pct": round(100.0 * errors / total, 2) if total else 0.0,
        "mean_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else None,
        "min_latency_ms": latencies[0] if latencies else None,
        "max_latency_ms": latencies[-1] if latencies else None,
        "p50_ms": percentile(latencies, 50),
        "p90_ms": percentile(latencies, 90),
        "p95_ms": percentile(latencies, 95),
        "p99_ms": percentile(latencies, 99),
        "throughput_rps": round(total / duration_s, 2) if duration_s > 0 else 0.0,
        "duration_s": round(duration_s, 2),
        "status_counts": {str(k): v for k, v in sorted(status_counts.items())},
        "latency_histogram": histogram,
    }
