"""Demo: build performance test content, measure it, triage it, chart it.

Runs the 4-workload suite across integrated / discrete / data center
profiles, prints the post-processed statistics, then re-runs the heavy
workload on discrete with an injected 15% slowdown to show triage
catching a regression, and writes health + trend reports to ``demo_out/``.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from graphics_perf_validation import (make_suite, make_workload, measure, post_process,
                                      run_matrix, triage, write_report)

ENVS = ["integrated", "discrete", "datacenter"]


def main():
    suite = make_suite()
    results = run_matrix(suite, ENVS, reps=25, seed=1)
    print("%-14s %-12s %8s %8s %8s %7s" % ("workload", "environment", "mean_ms", "p95_ms", "p99_ms", "fps"))
    for key in sorted(results):
        s = results[key]
        print("%-14s %-12s %8.2f %8.2f %8.2f %7.1f" % (
            s["workload"], s["environment"], s["mean_ms"], s["p95_ms"], s["p99_ms"], s["fps"]))

    # Triage demo: baseline is the same matrix at seed 2; the current run
    # re-measures heavy/discrete with an injected 15% slowdown.
    baselines = run_matrix(suite, ENVS, reps=25, seed=2)
    heavy = make_workload("scene-heavy", "heavy")
    slow_times = measure(heavy, "discrete", reps=25, seed=3, slowdown=1.15)
    slow_stats = post_process(slow_times)
    from graphics_perf_validation.measurement import cost_breakdown_ms
    from graphics_perf_validation.content import environment
    slow_stats["breakdown_ms"] = cost_breakdown_ms(heavy, environment("discrete"))
    slow_stats["workload"] = "scene-heavy"
    slow_stats["environment"] = "discrete"
    results[("scene-heavy", "discrete")] = slow_stats
    findings = triage(results, baselines)
    print("\nTriage (baseline seed 2, 5% p95 threshold):")
    for f in findings:
        reg = f["regression"]
        verdict = "REGRESSION +%s%%" % reg["change_pct"] if reg and reg["regressed"] else "ok"
        print("  %-14s %-12s %-8s %s" % (f["workload"], f["environment"], verdict, f["bottleneck"]))

    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo_out")
    health, trends = write_report(results, {}, out_dir)
    failed = [h for h in health if h["status"] == "FAIL"]
    print("\nHealth vs 16.7 ms budget: %d/%d PASS, %d FAIL; reports in demo_out/"
          % (len(health) - len(failed), len(health), len(failed)))


if __name__ == "__main__":
    main()
