"""Run the full digital-assistant evaluation and print the report."""

import json
import os

from assistant_eval.report import compare_with_baseline, load_baseline, run_eval, write_report

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    report = run_eval()
    baseline = load_baseline(os.path.join(HERE, "baseline.json"))
    comparison = compare_with_baseline(report, baseline)
    write_report(report, os.path.join(HERE, "eval_report.json"),
                 os.path.join(HERE, "eval_report.txt"))
    print(json.dumps({**report, "baseline_comparison": comparison}, indent=2))
    print("GATE:", "PASS" if report["gate_pass"] and not comparison["regressions"] else "FAIL")
    if comparison["regressions"]:
        print("Regressions vs baseline:", comparison["regressions"])


if __name__ == "__main__":
    main()
