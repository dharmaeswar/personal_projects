#!/usr/bin/env python3
"""CLI demo: validate seeded benefits records and print the TCOE report.

Usage: python run_tcoe_demo.py [--count N] [--out FILE]

Writes Power BI-ready dashboard rows to FILE (default
dashboards/tcoe_defect_dashboard.csv) and prints the validation summary,
the top root cause and the automation candidates.
"""
from __future__ import annotations

import argparse
import csv
import os

from claim_synthesis.tcoe import (
    automation_candidates,
    dashboard_rows,
    generate_benefits_records,
    root_cause_analysis,
    validate_benefits_record,
    validation_summary,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="TCOE validation demo.")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--out", default="dashboards/tcoe_defect_dashboard.csv")
    args = parser.parse_args()
    records = generate_benefits_records(count=args.count)
    all_violations = [v for record in records
                      for v in validate_benefits_record(record)]
    summary = validation_summary(records)
    causes = root_cause_analysis(all_violations)
    candidates = automation_candidates(all_violations)
    rows = dashboard_rows(summary, causes)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["metric", "dimension", "value"])
        writer.writeheader()
        writer.writerows(rows)
    print(f"Records validated: {summary['total']} "
          f"({summary['passed']} passed, {summary['failed']} failed)")
    print(f"Defect rate: {summary['defect_rate']:.1%}; "
          f"violations found: {summary['violations']}")
    if causes:
        top = causes[0]
        print(f"Top root cause: {top['rule']} — {top['count']} of "
              f"{summary['violations']} violations ({top['share']:.0%})")
    print(f"Automation candidates: {len(candidates)}")
    for candidate in candidates:
        print(f"  {candidate['rule']}: {candidate['count']} failures")
    print(f"Dashboard rows written to {args.out} ({len(rows)} rows)")


if __name__ == "__main__":
    main()
