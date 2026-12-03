"""Measurement and post-processing of performance statistics.

Runs a workload against an environment profile through a transparent
cost model, collects frame times over repeated runs, and post-processes
them into the statistics a validation report needs: mean, median, p50 /
p95 / p99, min / max, standard deviation, and throughput (frames/sec).
The cost breakdown (vertex / fragment / memory / setup shares) is kept
alongside the stats so triage can point at the likely bottleneck.
"""

import math
import random
import statistics

from .content import SETUP_OVERHEAD_MS, environment


def cost_breakdown_ms(workload, env):
    """Split one frame's modeled time (ms) into vertex/fragment/memory/setup."""
    vertex_ms = workload.triangles / env["vertex_rate"] * 1000.0
    fragment_ms = workload.alu_ops / env["fragment_rate"] * 1000.0
    memory_ms = workload.bytes / (env["bandwidth_gbs"] * 1e9) * 1000.0
    return {"vertex_ms": vertex_ms, "fragment_ms": fragment_ms,
            "memory_ms": memory_ms, "setup_ms": SETUP_OVERHEAD_MS}


def model_frame_ms(workload, env):
    """Deterministic modeled frame time (ms) with no jitter."""
    return sum(cost_breakdown_ms(workload, env).values())


def measure(workload, env_name, reps=25, seed=1, jitter_pct=0.02, slowdown=1.0):
    """Measure a workload: ``reps`` frame times with seeded +/- jitter.

    ``slowdown`` multiplies every frame time (use > 1.0 to simulate a
    regression for triage demos). Returns a list of frame times in ms.
    """
    env = environment(env_name)
    base = model_frame_ms(workload, env) * slowdown
    rng = random.Random(seed)
    return [base * (1.0 + rng.uniform(-jitter_pct, jitter_pct)) for _ in range(reps)]


def percentile(sorted_values, pct):
    """Nearest-rank percentile of an already-sorted list."""
    if not sorted_values:
        raise ValueError("percentile of an empty list")
    rank = math.ceil(pct / 100.0 * len(sorted_values))
    return sorted_values[max(0, min(rank, len(sorted_values)) - 1)]


def post_process(frame_times_ms):
    """Post-process raw frame times into a statistics dict."""
    if not frame_times_ms:
        raise ValueError("no frame times to post-process")
    values = sorted(frame_times_ms)
    mean = statistics.fmean(values)
    return {
        "count": len(values),
        "mean_ms": mean,
        "median_ms": statistics.median(values),
        "p50_ms": percentile(values, 50),
        "p95_ms": percentile(values, 95),
        "p99_ms": percentile(values, 99),
        "min_ms": values[0],
        "max_ms": values[-1],
        "stdev_ms": statistics.pstdev(values) if len(values) > 1 else 0.0,
        "fps": 1000.0 / mean,
    }


def run_matrix(workloads, env_names, reps=25, seed=1):
    """Measure every workload in every environment; return {(workload, env): stats}."""
    results = {}
    for workload in workloads:
        for env_name in env_names:
            env = environment(env_name)
            times = measure(workload, env_name, reps=reps, seed=seed)
            stats = post_process(times)
            stats["breakdown_ms"] = cost_breakdown_ms(workload, env)
            stats["workload"] = workload.name
            stats["environment"] = env_name
            results[(workload.name, env_name)] = stats
    return results
