"""Build and test analytics: find what slows engineers down, with data.

Robinhood's Developer Infrastructure team measures success by how
much time it gives back to engineers — shorter build times, fewer
flaky tests. This module does that analysis over synthetic CI run
records: it flags flaky tests, separates them from tests that are
simply broken, ranks build stages by time, and ranks the fixes most
likely to give time back.

Input: a list of CI runs (see ``ci_runs.json``). Each run records the
service, the per-stage durations in seconds (checkout, build, test,
package, deploy) and the per-test outcome (pass / fail / skip).

All data is synthetic and local. Nothing here is a claim about any
real CI system, build farm, or test suite.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

STAGES = ("checkout", "build", "test", "package", "deploy")

# A test counts as flaky only when it has both passed and failed, has
# been seen at least this many times, and fails at least this often.
MIN_RUNS_FOR_FLAKY = 3
MIN_FLAKE_RATE = 0.10

# Improvement estimates assume fixing the slowest stage cuts 20% of
# its time; the assumption is stated wherever the number is shown.
SLOWEST_STAGE_CUT = 0.20


def load_ci_runs(path: str | Path) -> list[dict]:
    """Load CI run records from a JSON file (a list of run dicts)."""
    runs = json.loads(Path(path).read_text())
    if not isinstance(runs, list):
        raise ValueError("CI run file must contain a JSON list of runs")
    return [r for r in runs if isinstance(r, dict)]


def test_stats(runs: list[dict]) -> dict[str, dict]:
    """Per-test counts: runs seen, passes, failures, flake rate.

    Skipped results do not count as a run for that test. A test that
    never ran is absent from the result.
    """
    stats: dict[str, dict] = {}
    for run in runs:
        for result in run.get("tests", []) or []:
            name = result.get("name")
            status = result.get("status")
            if not name or status not in ("pass", "fail"):
                continue
            entry = stats.setdefault(
                name, {"runs": 0, "passes": 0, "failures": 0}
            )
            entry["runs"] += 1
            if status == "pass":
                entry["passes"] += 1
            else:
                entry["failures"] += 1
    for entry in stats.values():
        entry["flake_rate"] = (
            round(entry["failures"] / entry["runs"], 3)
            if entry["runs"]
            else 0.0
        )
    return stats


def flaky_tests(
    stats: dict[str, dict],
    min_runs: int = MIN_RUNS_FOR_FLAKY,
    min_rate: float = MIN_FLAKE_RATE,
) -> list[dict]:
    """Tests that both pass and fail: flaky, ranked by failures desc.

    A test that fails every time is broken, not flaky, and is left
    out here (see :func:`broken_tests`).
    """
    flaky = []
    for name, entry in stats.items():
        if (
            entry["runs"] >= min_runs
            and entry["passes"] > 0
            and entry["failures"] > 0
            and entry["flake_rate"] >= min_rate
        ):
            flaky.append({"name": name, **entry})
    flaky.sort(key=lambda t: (-t["failures"], -t["flake_rate"], t["name"]))
    return flaky


def broken_tests(stats: dict[str, dict]) -> list[dict]:
    """Tests that fail on every run they appear in."""
    broken = [
        {"name": name, **entry}
        for name, entry in stats.items()
        if entry["runs"] > 0 and entry["failures"] == entry["runs"]
    ]
    broken.sort(key=lambda t: (-t["runs"], t["name"]))
    return broken


def stage_summary(runs: list[dict]) -> dict[str, dict]:
    """Per-stage build time: total / mean seconds and share of all time."""
    totals: dict[str, float] = defaultdict(float)
    counts: dict[str, int] = defaultdict(int)
    for run in runs:
        for stage in run.get("stages", []) or []:
            name = stage.get("name")
            seconds = stage.get("seconds")
            if name in STAGES and isinstance(seconds, (int, float)):
                totals[name] += float(seconds)
                counts[name] += 1
    grand_total = sum(totals.values())
    summary = {}
    for name in STAGES:
        total = totals.get(name, 0.0)
        count = counts.get(name, 0)
        summary[name] = {
            "total_seconds": round(total, 1),
            "mean_seconds": round(total / count, 1) if count else 0.0,
            "runs": count,
            "share_pct": (
                round(100 * total / grand_total, 1) if grand_total else 0.0
            ),
        }
    return summary


def slowest_stage(summary: dict[str, dict]) -> str | None:
    """Name of the stage with the largest total time, or None."""
    if not summary or all(v["total_seconds"] == 0 for v in summary.values()):
        return None
    return max(summary, key=lambda name: summary[name]["total_seconds"])


def retry_minutes_wasted(runs: list[dict], stats: dict[str, dict]) -> float:
    """Estimated CI minutes lost to retrying failed test stages.

    Each failed run is assumed to trigger one retry of that run's
    test stage; the estimate sums the test-stage seconds of every
    run in which at least one test failed. It is an estimate, not a
    measured cost, and is labelled as one wherever it is shown.
    """
    test_stage_by_run: dict[str, float] = {}
    for run in runs:
        run_id = run.get("run_id")
        for stage in run.get("stages", []) or []:
            if stage.get("name") == "test" and isinstance(
                stage.get("seconds"), (int, float)
            ):
                test_stage_by_run[run_id] = float(stage["seconds"])
    wasted_seconds = 0.0
    for run in runs:
        failed = any(
            r.get("status") == "fail" for r in run.get("tests", []) or []
        )
        if failed:
            wasted_seconds += test_stage_by_run.get(run.get("run_id"), 0.0)
    return round(wasted_seconds / 60, 1)


def rank_improvements(runs: list[dict]) -> list[dict]:
    """Ranked fixes, most time given back first.

    Two kinds of fix: quarantine or fix a flaky test (saves the retry
    cost of its failures), and cut the slowest build stage (assumed
    20% cut — stated in the detail line). Each entry carries its
    estimated minutes saved per the same set of runs.
    """
    stats = test_stats(runs)
    summary = stage_summary(runs)
    improvements: list[dict] = []

    mean_test_seconds = summary["test"]["mean_seconds"]
    for test in flaky_tests(stats):
        saved = round(test["failures"] * mean_test_seconds / 60, 1)
        improvements.append(
            {
                "kind": "flaky-test",
                "name": test["name"],
                "detail": (
                    f"failed {test['failures']} of {test['runs']} runs "
                    f"(flake rate {test['flake_rate']:.0%}); "
                    f"each failure retries the test stage "
                    f"(~{mean_test_seconds:.0f}s)"
                ),
                "estimated_minutes_saved": saved,
            }
        )

    slow = slowest_stage(summary)
    if slow:
        saved = round(
            summary[slow]["total_seconds"] * SLOWEST_STAGE_CUT / 60, 1
        )
        improvements.append(
            {
                "kind": "slow-stage",
                "name": slow,
                "detail": (
                    f"{summary[slow]['total_seconds']:.0f}s total across "
                    f"{summary[slow]['runs']} runs "
                    f"({summary[slow]['share_pct']:.0f}% of all build time); "
                    f"assumes a 20% cut"
                ),
                "estimated_minutes_saved": saved,
            }
        )

    improvements.sort(
        key=lambda i: (-i["estimated_minutes_saved"], i["name"])
    )
    return improvements
