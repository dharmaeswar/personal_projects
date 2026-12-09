"""Governance dashboard: effectiveness metrics from a control run."""

import csv
import json

from .controls import dq_score, failing_by_severity
from .lineage import coverage


def build_metrics(results, triaged, reconciliation_diff):
    """Compute the dashboard metrics for one control run."""
    auto = sum(1 for t in triaged if t.auto_approved)
    return {
        "controls_run": len(results),
        "controls_passed": sum(1 for r in results if r.passed),
        "controls_failed": sum(1 for r in results if not r.passed),
        "dq_score": round(dq_score(results), 3),
        "offending_rows_by_severity": failing_by_severity(results),
        "issues_triaged": len(triaged),
        "auto_approved_actions": auto,
        "human_approval_required": len(triaged) - auto,
        "governance_coverage": coverage(results),
        "reconciliation_max_abs_diff": round(reconciliation_diff, 2),
        "reconciliation_passed": reconciliation_diff < 0.01,
    }


def write_dashboard_csv(metrics, path):
    """Write the headline metrics as a one-row CSV for BI tools."""
    flat = {
        "controls_run": metrics["controls_run"],
        "controls_passed": metrics["controls_passed"],
        "controls_failed": metrics["controls_failed"],
        "dq_score": metrics["dq_score"],
        "issues_triaged": metrics["issues_triaged"],
        "auto_approved_actions": metrics["auto_approved_actions"],
        "human_approval_required": metrics["human_approval_required"],
        "governed_fields": metrics["governance_coverage"]["governed_fields"],
        "fields_with_controls": metrics["governance_coverage"]["fields_with_controls"],
        "governance_coverage": metrics["governance_coverage"]["coverage"],
        "reconciliation_max_abs_diff": metrics["reconciliation_max_abs_diff"],
        "reconciliation_passed": metrics["reconciliation_passed"],
    }
    with open(path, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(flat))
        writer.writeheader()
        writer.writerow(flat)
    return flat


def write_dashboard_json(metrics, results, triaged, path):
    payload = {
        "metrics": metrics,
        "controls": [r.to_dict() for r in results],
        "triage": [t.to_dict() for t in triaged],
    }
    with open(path, "w") as fh:
        json.dump(payload, fh, indent=2)
    return payload
