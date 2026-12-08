"""Run the Metro 2 furnishing validation cycle.

Parses this month's furnished file and last month's file, runs the
pre-submission validation rules and month-over-month checks,
reconciles the file to the servicing extract, and writes
furnishing_report.txt and defect_report.csv.

Exits non-zero while any blocking defect or reconciliation variance
remains, so the cycle can sit behind a pre-transmission gate.
"""

import csv
import sys
from datetime import date
from pathlib import Path

from metro2.data import build_dataset
from metro2.disputes import dispute_summary
from metro2.parser import parse_file
from metro2.reconcile import reconcile
from metro2.report import defect_report, render_text_report
from metro2.rules import run_all

HERE = Path(__file__).parent
AS_OF = date(2026, 12, 8)


def main():
    furnished_text, prior_text, servicing, disputes = build_dataset()
    records, parse_errors = parse_file(furnished_text)
    prior_records, prior_errors = parse_file(prior_text)
    parse_errors.extend(prior_errors)
    results = run_all(records, prior_records)
    variances = reconcile(records, servicing)
    report = defect_report(results, len(records))
    summary = dispute_summary(disputes, AS_OF)
    text = render_text_report(report, variances, summary, parse_errors)
    (HERE / "furnishing_report.txt").write_text(text)
    with open(HERE / "defect_report.csv", "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["rule", "account", "passed", "detail"])
        for item in results:
            writer.writerow([item["rule"], item["account"],
                             item["passed"], item["detail"]])
        writer.writerow([])
        writer.writerow(["kind", "account", "field", "furnished",
                         "servicing", "detail"])
        for item in variances:
            writer.writerow([item["kind"], item["account"], item["field"],
                             item["furnished"], item["servicing"],
                             item["detail"]])
    print(text)
    if report["blocking"] or variances:
        print(f"GATE BLOCKED: {report['blocking']} blocking defects, "
              f"{len(variances)} reconciliation variances")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
