#!/usr/bin/env python3
"""Run the business-development analytics scorecard.

Usage: python run_bd_analytics.py [--out DIR]
Writes bd_scorecard.txt and bd_scorecard.csv. Exits non-zero if the
SQL/Python reconciliation or user-story validation fails.
"""

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from credit_review_bi.bd_analytics import build_bd_report, format_bd_report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=".", help="output directory")
    args = parser.parse_args()

    report = build_bd_report()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "bd_scorecard.txt").write_text(format_bd_report(report))
    with open(out / "bd_scorecard.csv", "w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["objective", "key_result", "metric", "actual",
                         "target", "progress_pct", "status"])
        for r in report["scorecard"]:
            writer.writerow([r["objective"], r["key_result"], r["metric"],
                             r["actual"], r["target"], r["progress_pct"],
                             r["status"]])
    print(format_bd_report(report))
    problems = (report["reconciliation"]["mismatches"]
                + report["stories"]["problems"])
    if problems:
        print("FAILED:", problems)
        return 1
    print("Reconciliation and story validation passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
