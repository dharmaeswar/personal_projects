"""CI gate: turn a test run into a verdict a pipeline step can enforce.

Verdicts:
- PASS (exit 0): no failures.
- NEEDS_REVIEW (exit 1): failures are only flaky or infra — safe to retry,
  but a human should look before merging.
- BLOCK (exit 2): any assertion, dependency, config, or unknown failure —
  a real regression or a broken environment that must be fixed first.

The JSON payload is what the gate posts back to the review system; the
text report is what a human reads in the log.
"""

import json

from .classifier import ASSERTION, CONFIG, DEPENDENCY, FLAKY, INFRA, TIMEOUT, UNKNOWN
from .flakiness import flake_report
from .rag import RagPipeline

# Categories that block the merge on their own.
BLOCKING = {ASSERTION, DEPENDENCY, CONFIG, UNKNOWN}
# Categories that only need review (retryable / environmental).
REVIEW_ONLY = {FLAKY, INFRA, TIMEOUT}

EXIT_CODES = {"pass": 0, "needs_review": 1, "block": 2}


def gate_run(results, history=(), pipeline=None, top_k=3):
    """Run the full gate over one CI run's results.

    Returns a report dict with the verdict, exit code, per-failure triage
    notes, flakiness rows, and counts. ``history`` is the flat run history
    used for flakiness detection and the flaky classifier rule.
    """
    pipeline = pipeline or RagPipeline()
    triaged = pipeline.triage_run(results, history, top_k=top_k)
    failures = [t for t in triaged if t.get("status") == "fail"]
    flakes = flake_report(history) if history else []

    categories = {t["category"] for t in failures}
    if not failures:
        verdict = "pass"
    elif categories & BLOCKING:
        verdict = "block"
    else:
        verdict = "needs_review"

    return {
        "verdict": verdict,
        "exit_code": EXIT_CODES[verdict],
        "total": len(results),
        "passed": len(results) - len(failures),
        "failed": len(failures),
        "by_category": {
            cat: sum(1 for t in failures if t["category"] == cat)
            for cat in sorted(categories)
        },
        "failures": failures,
        "flaky_tests": [row for row in flakes if row["flaky"]],
        "flake_report": flakes,
    }


def render_text(report):
    """Human-readable text report for the CI log."""
    lines = [
        f"QE TRIAGE GATE — verdict: {report['verdict'].upper()} "
        f"(exit {report['exit_code']})",
        f"Tests: {report['total']} total, {report['passed']} passed, "
        f"{report['failed']} failed",
    ]
    if report["by_category"]:
        lines.append(
            "Failures by category: "
            + ", ".join(f"{k}={v}" for k, v in report["by_category"].items())
        )
    for failure in report["failures"]:
        lines.append("")
        lines.append(f"- {failure['test']} [{failure['category']}]")
        lines.append(f"  {failure['summary']}")
    if report["flaky_tests"]:
        lines.append("")
        lines.append("Flaky tests (pass and fail across runs):")
        for row in report["flaky_tests"]:
            lines.append(
                f"- {row['test']}: flake rate {row['flake_rate']} "
                f"({row['fails']} fails / {row['runs']} runs)"
            )
    return "\n".join(lines) + "\n"


def write_reports(report, json_path, text_path):
    """Write the JSON payload and the text report to disk."""
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2, sort_keys=True)
    with open(text_path, "w", encoding="utf-8") as fh:
        fh.write(render_text(report))
    return json_path, text_path
