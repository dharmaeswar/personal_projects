"""Evaluation runner: seeded 6-task eval, prints the gate verdict."""

import json

from workbench.evaluation import run_evaluation


def main():
    report = run_evaluation()
    print("Tasks: %d  Passed: %d  Gate: %s" % (report["tasks"], report["passed"], report["gate"]))
    for item in report["results"]:
        checks = ", ".join(
            "%s=%s" % (name, "ok" if ok else "FAIL") for name, ok in item["checks"].items()
        )
        print("  %-10s %-4s  %s" % (item["task"], "PASS" if item["passed"] else "FAIL", checks))
    with open("evaluation_report.json", "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    print("Report written to evaluation_report.json")


if __name__ == "__main__":
    main()
