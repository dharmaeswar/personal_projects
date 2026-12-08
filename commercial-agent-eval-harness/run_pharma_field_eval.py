#!/usr/bin/env python3
"""Run the pharma field-engagement / omnichannel evaluation.

Usage:
    python run_pharma_field_eval.py [--report pharma_field_report.json]

Ranks the synthetic HCP book, checks every acceptance case, and runs
the groundedness gate over the four draft scenarios. Writes a JSON
report and exits 0 only when every case passes and the clean draft is
fully grounded.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from agent_eval.pharma_field import evaluate_pharma_suite

HERE = os.path.dirname(os.path.abspath(__file__))


def render_text(report):
    lines = ["Commercial Agent Eval Harness — pharma field-engagement report",
             ""]
    lines.append("Ranked next-best actions (top 5):")
    for row in report["ranked"][:5]:
        lines.append(f"  {row['hcp_id']} {row['name']} "
                     f"({row['therapeutic_area']}, event={row['event']}): "
                     f"score {row['score']}, {row['channel']} — "
                     f"{row['reason']}")
    lines.append("")
    for case in report["cases"]:
        mark = "PASS" if case["passed"] else "FAIL"
        lines.append(f"[{mark}] {case['case_id']} ({case['hcp_id']}): "
                     f"expected {case['expected_channel']}, got "
                     f"{case['actual_channel']}, score {case['score']}")
        for failure in case["failures"]:
            lines.append(f"       - {failure}")
    lines.append("")
    for name, data in report["drafts"].items():
        lines.append(f"{name}: {data['supported']}/{data['total']} "
                     f"supported, groundedness {data['groundedness']}")
        for v in data["verdicts"]:
            lines.append(f"  {v['claim_id']}: {v['verdict']} — "
                         f"{v['detail']}")
    lines.append("")
    lines.append(f"Overall: {'PASS' if report['passed'] else 'FAIL'} "
                 f"({report['passed_cases']}/{report['total_cases']} cases, "
                 f"clean draft grounded: "
                 f"{report['clean_draft_grounded']})")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", default="pharma_field_report.json")
    args = parser.parse_args()

    report = evaluate_pharma_suite()
    with open(os.path.join(HERE, args.report), "w") as fh:
        json.dump(report, fh, indent=2)
    with open(os.path.join(HERE, "pharma_field_report.txt"), "w") as fh:
        fh.write(render_text(report))
    print(render_text(report))
    print(f"report written to {args.report}")
    sys.exit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
