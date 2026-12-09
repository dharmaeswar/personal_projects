"""Run every stage over the seeded examples and print one summary.

Usage:
    python run_automation.py [--matlab FILE] [--spec FILE]
                             [--log FILE] [--out DIR]

Exit code 0 when every stage passes, 1 otherwise.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from tool_test_automation import install_kit, log_debug, matlab_check
from tool_test_automation import regression, report


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Semiconductor tool test automation run")
    here = os.path.dirname(os.path.abspath(__file__))
    parser.add_argument("--matlab", default=os.path.join(
        here, "examples", "control_script.m"))
    parser.add_argument("--spec", default=os.path.join(
        here, "examples", "recipe_spec.json"))
    parser.add_argument("--log", default=os.path.join(
        here, "examples", "debug.log"))
    parser.add_argument("--out", default=os.path.join(here, "out"))
    args = parser.parse_args(argv)

    with open(args.matlab, encoding="utf-8") as fh:
        findings = matlab_check.check_script(fh.read())
    summary = matlab_check.summarize(findings)

    with open(args.spec, encoding="utf-8") as fh:
        suite = regression.run_suite(json.load(fh))

    with open(args.log, encoding="utf-8") as fh:
        triage = log_debug.triage(log_debug.parse_log(fh.read()))

    kit_files = {}
    for root, _dirs, names in os.walk(os.path.join(here, "examples")):
        for name in names:
            path = os.path.join(root, name)
            rel = os.path.relpath(path, here)
            with open(path, "rb") as fh:
                kit_files[rel] = fh.read()
    manifest = install_kit.build_manifest(kit_files)
    kit_problems = install_kit.verify_kit(manifest, kit_files)

    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "regression_report.json"),
              "w", encoding="utf-8") as fh:
        fh.write(report.write_json_report(suite))
    with open(os.path.join(args.out, "regression_report.csv"),
              "w", encoding="utf-8") as fh:
        fh.write(report.write_csv_report(suite))

    result = {
        "matlab": {"findings": len(findings), **summary},
        "regression": {
            "scenarios_passed": "%d/%d" % (suite["passed"],
                                            suite["total"]),
            "steps_passed": "%d/%d" % (suite["steps_passed"],
                                       suite["steps_total"]),
        },
        "install_kit": {"files": len(manifest["files"]),
                        "problems": kit_problems},
        "debug_log": {
            "total": triage["total"],
            "by_level": triage["by_level"],
            "top_errors": triage["top_errors"],
            "unparsed": triage["unparsed"],
        },
    }
    print(json.dumps(result, indent=2, sort_keys=True))
    ok = (summary["errors"] == 0 and suite["failed"] == 0
          and not kit_problems)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
