"""End-to-end demo: profile, control, triage, report.

Builds the seeded commercial-lending database, runs all 11 SQL data-quality
controls, triages every failure with the deterministic AI agent, reconciles
segment aggregates two ways, and writes the governance reports.

Usage: python run_pipeline.py
Writes: dq_report.txt, dq_report.json, dashboard_metrics.csv
Exits non-zero while any control fails, so it can sit behind a scheduled
job or CI gate.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cb_dq_ai import agent, controls, dashboard, data, lineage, profiling

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    conn = data.build_db()
    counts = data.row_counts(conn)
    results = controls.run_controls(conn)
    triaged = agent.triage_all(results)
    _, _, recon_diff = profiling.reconcile_segment_outstanding(conn)
    metrics = dashboard.build_metrics(results, triaged, recon_diff)
    summary = agent.automation_summary(triaged)

    lines = []
    lines.append("Commercial Banking Data Quality & AI Automation")
    lines.append("=" * 55)
    lines.append("")
    lines.append("Rows profiled: %d borrowers, %d loans, %d payments"
                 % (counts["borrowers"], counts["loans"], counts["payments"]))
    lines.append("Controls run: %d, passed: %d, failed: %d"
                 % (metrics["controls_run"], metrics["controls_passed"],
                    metrics["controls_failed"]))
    lines.append("Data-quality score: %.3f" % metrics["dq_score"])
    lines.append("Governance coverage: %d of %d governed fields have controls (%.0f%%)"
                 % (metrics["governance_coverage"]["fields_with_controls"],
                    metrics["governance_coverage"]["governed_fields"],
                    metrics["governance_coverage"]["coverage"] * 100))
    lines.append("Reconciliation (segment outstanding, SQL vs Python): "
                 "max abs diff %.2f, %s"
                 % (recon_diff, "PASS" if metrics["reconciliation_passed"] else "FAIL"))
    lines.append("")
    lines.append("Failed controls:")
    for r in results:
        if r.passed:
            continue
        lines.append("  %s [%s] %s — %d offending row(s), owner %s"
                     % (r.check_id, r.severity, r.description,
                        len(r.offenders), r.owner))
    lines.append("")
    lines.append("AI triage (highest impact first):")
    for t in triaged:
        gate = "AUTO-APPROVED" if t.auto_approved else "NEEDS HUMAN APPROVAL"
        lines.append("  %s impact=%d [%s] %s"
                     % (t.check_id, t.impact, gate, t.remediation))
        lines.append("      root cause: %s" % t.root_cause)
    lines.append("")
    lines.append("Automation: %d of %d triaged issues auto-approved (%.0f%%); "
                 "%d need a human steward."
                 % (summary["auto_approved_actions"], summary["issues_triaged"],
                    summary["automation_rate"] * 100,
                    summary["human_approval_required"]))

    report = "\n".join(lines) + "\n"
    with open(os.path.join(HERE, "dq_report.txt"), "w") as fh:
        fh.write(report)
    dashboard.write_dashboard_json(
        metrics, results, triaged, os.path.join(HERE, "dq_report.json"))
    dashboard.write_dashboard_csv(
        metrics, os.path.join(HERE, "dashboard_metrics.csv"))
    print(report)
    return 0 if metrics["controls_failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
