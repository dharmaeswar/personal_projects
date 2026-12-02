#!/usr/bin/env python3
"""Run the full GenAI validation, then the CI quality gate over it.

Usage:
    python3 run_quality_gate.py [--baseline validation_report.json]
                                [--out quality_gate_report.json]
                                [--no-regression]

Exit code 0 only when the gate passes AND no regression vs the baseline
is found; 1 otherwise, so a CI job can fail the build on it. The gate
report is written as JSON (--out) plus a plain-text summary
(quality_gate_report.txt).

The baseline defaults to the last recorded validation_report.json. Use
--no-regression to skip the baseline comparison (for example on the
first run, before any baseline exists).
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from genai_validation import run_validation
from genai_validation.quality_gate import build_gate_report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", default="validation_report.json")
    parser.add_argument("--out", default="quality_gate_report.json")
    parser.add_argument("--no-regression", action="store_true")
    args = parser.parse_args()

    results = run_validation()
    baseline = None
    baseline_note = "baseline comparison skipped"
    if not args.no_regression:
        baseline_path = Path(args.baseline)
        if baseline_path.exists():
            baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
            baseline_note = f"baseline: {args.baseline}"
        else:
            baseline_note = f"baseline {args.baseline} not found; comparison skipped"

    report = build_gate_report(results, baseline)
    Path(args.out).write_text(json.dumps(report, indent=2), encoding="utf-8")

    lines = [
        "GenAI Model Validation — CI Quality Gate",
        f"Cases validated: {results['cases']} ({baseline_note})",
        "",
        "Gate checks:",
    ]
    for check in report["gate"]["checks"]:
        mark = "PASS" if check["passed"] else "FAIL"
        lines.append(
            f"  [{mark}] {check['metric']}: observed {check['observed']} "
            f"vs threshold {check['threshold']} ({check['direction']})"
        )
    lines.append(f"Gate verdict: {report['gate']['verdict']}")
    if report["regression"] is not None:
        lines.append("")
        lines.append("Regression vs baseline:")
        if report["regression"]["regressions"]:
            for reg in report["regression"]["regressions"]:
                lines.append(
                    f"  [REGRESSION] {reg['metric']}: {reg['baseline']} -> "
                    f"{reg['current']} (delta {reg['delta']}, "
                    f"tolerance {reg['tolerance']})"
                )
        else:
            lines.append("  No regressions beyond tolerance.")
        for imp in report["regression"]["improvements"]:
            lines.append(
                f"  [IMPROVED] {imp['metric']}: {imp['baseline']} -> "
                f"{imp['current']} (delta {imp['delta']})"
            )
        if report["regression"]["skipped"]:
            lines.append(
                "  Skipped (missing from a run): "
                + ", ".join(report["regression"]["skipped"])
            )
        lines.append(f"Regression verdict: {report['regression']['verdict']}")
    lines.append("")
    if report["blocking"]:
        lines.append("Blocking: " + "; ".join(report["blocking"]))
    lines.append(f"Overall verdict: {report['verdict']}")
    Path("quality_gate_report.txt").write_text("\n".join(lines) + "\n",
                                               encoding="utf-8")
    print("\n".join(lines))
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
