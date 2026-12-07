#!/usr/bin/env python3
"""Run the Agent Oversight Console demo.

Runs a batch of long-horizon agent tasks twice — once as-is, once with the
stall fix applied — writes a report (JSON + plain text), and optionally
serves the dashboard.

Usage:
    python run_console.py [--seed 0] [--tasks 30] [--serve] [--port 8000]
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from oversight_console import diagnostics, metrics, oversight
from oversight_console.runtime import TASK_TEMPLATES, run_batch
from oversight_console.server import serve
from oversight_console.store import TaskStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--tasks", type=int, default=30,
                        help="tasks per template, per run (baseline and fixed)")
    parser.add_argument("--serve", action="store_true",
                        help="serve the dashboard after running")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--out", default="oversight_report.json")
    args = parser.parse_args()

    baseline, fixed = [], []
    for template in TASK_TEMPLATES:
        baseline.extend(run_batch(template, args.tasks, args.seed))
        fixed.extend(run_batch(template, args.tasks, args.seed, fixed=True))

    comparison = diagnostics.compare_runs(baseline, fixed)
    readout = metrics.usage_readout(baseline + fixed)
    # Sampled review of the first baseline task whose 20% sample is non-empty
    # (a 6-step task can draw an empty sample at a given seed; keep it honest
    # by reporting the first task that actually has steps to review).
    review = None
    for i, task in enumerate(baseline):
        candidate = oversight.review_summary(task, seed=i)
        if candidate["steps_reviewed"] > 0:
            review = candidate
            break
    stalls = diagnostics.aggregate_stalls(baseline)

    report = {
        "seed": args.seed,
        "tasks_per_template": args.tasks,
        "comparison": comparison,
        "usage": readout,
        "stalls_baseline": stalls,
        "sample_review_first_task": review,
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    txt_path = os.path.splitext(args.out)[0] + ".txt"
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write("Agent Oversight Console — report\n")
        f.write(f"Tasks: {len(baseline)} baseline + {len(fixed)} fixed "
                f"(seed {args.seed})\n")
        f.write(f"Success rate: {comparison['success_rate_before']} -> "
                f"{comparison['success_rate_after']} "
                f"(+{comparison['improvement_points']})\n")
        f.write(f"Top stall reason (baseline): {stalls['top_reason']} "
                f"({stalls['top_reason_share']:.0%} of stalls)\n")
        f.write(f"Sampled review of {review['task_id']}: "
                f"{review['steps_reviewed']} of {review['steps_total']} steps "
                f"reviewed, {review['review_burden_saved_pct']}% of review "
                f"work saved, estimated error rate 95% CI "
                f"{review['estimated_error_rate_ci']}\n")
        f.write(f"Total cost across all runs: ${readout['total_cost_usd']}\n")

    store = TaskStore("tasks.json")
    store.add_many(baseline + fixed)

    print(f"Ran {len(baseline)} baseline + {len(fixed)} fixed tasks "
          f"(seed {args.seed})")
    print(f"Success rate: {comparison['success_rate_before']} -> "
          f"{comparison['success_rate_after']}")
    print(f"Top stall reason: {stalls['top_reason']}")
    print(f"Report: {args.out} and {txt_path}")

    if args.serve:
        serve(store, port=args.port)


if __name__ == "__main__":
    main()
