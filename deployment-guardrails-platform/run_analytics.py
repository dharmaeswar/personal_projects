"""Runner: analyse synthetic CI runs and rank what to fix first.

Prints the flaky tests, the broken tests, the build-stage time
breakdown, and the ranked improvements — the fixes most likely to
give engineers their time back.

Usage:  python run_analytics.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from deployment_guardrails.build_analytics import (
    broken_tests,
    flaky_tests,
    rank_improvements,
    retry_minutes_wasted,
    slowest_stage,
    stage_summary,
    test_stats,
    load_ci_runs,
)

ROOT = Path(__file__).resolve().parent


def main() -> int:
    runs = load_ci_runs(ROOT / "ci_runs.json")
    stats = test_stats(runs)
    summary = stage_summary(runs)

    print(f"CI runs analysed: {len(runs)}")
    print()
    print("Flaky tests (pass and fail across runs):")
    for test in flaky_tests(stats):
        print(
            f"  {test['name']}: failed {test['failures']} of "
            f"{test['runs']} runs (flake rate {test['flake_rate']:.0%})"
        )
    print()
    print("Broken tests (fail on every run — not flaky, just broken):")
    for test in broken_tests(stats):
        print(f"  {test['name']}: failed {test['failures']} of {test['runs']} runs")
    print()
    print("Build-stage time (share of all CI time):")
    for name, entry in summary.items():
        print(
            f"  {name}: {entry['total_seconds']:.0f}s total, "
            f"{entry['mean_seconds']:.0f}s mean, {entry['share_pct']:.0f}%"
        )
    print(f"Slowest stage: {slowest_stage(summary)}")
    print(
        f"Estimated minutes lost to test-stage retries: "
        f"{retry_minutes_wasted(runs, stats)}"
    )
    print()
    print("Ranked improvements (most time given back first):")
    for rank, improvement in enumerate(rank_improvements(runs), start=1):
        print(
            f"  {rank}. [{improvement['kind']}] {improvement['name']} — "
            f"~{improvement['estimated_minutes_saved']} min saved: "
            f"{improvement['detail']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
