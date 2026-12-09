"""JSON / CSV pass-fail summaries for regression runs."""

import csv
import io
import json


def write_json_report(suite_result):
    """Serialise a run_suite() result to a JSON string."""
    return json.dumps(suite_result, indent=2, sort_keys=True)


def write_csv_report(suite_result):
    """Serialise per-step results to CSV text.

    Columns: scenario, step, action, passed, failures.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["scenario", "step", "action", "passed",
                     "failures"])
    for scenario in suite_result["scenarios"]:
        for step in scenario["steps"]:
            writer.writerow([
                scenario["name"],
                step["name"],
                step["action"],
                "PASS" if step["passed"] else "FAIL",
                "; ".join(step["failures"]),
            ])
    return buffer.getvalue()
