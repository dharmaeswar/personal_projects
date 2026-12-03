"""Run the full Fraud & Risk Operations analytics and write the report.

Usage:  python run_ops_analytics.py [--out-dir DIR]

Writes ops_report.json (machine-readable) and ops_report.txt (readable)
into the out-dir (default: the project root).
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from fraud_ops import automation, linkage, ops, patterns, policy, validation
from fraud_ops.data import generate_cases, policy_change_date

OPS_DASHBOARD_PANELS = [
    {"title": "Fraud rate by pattern", "metric": "fraud_rate", "group_by": "pattern"},
    {"title": "Fraud loss by channel", "metric": "fraud_loss_usd", "group_by": "channel"},
    {"title": "SLA attainment by queue", "metric": "sla_attainment", "group_by": "queue"},
    {"title": "Open backlog aging", "metric": "open_cases", "group_by": "aging_bucket"},
    {"title": "Cases per day", "metric": "cases_per_day"},
    {"title": "Dispute rate", "metric": "dispute_rate"},
]

ALERT_THRESHOLDS = {
    "sla_attainment": {"threshold": 0.85, "direction": "below", "severity": "critical"},
    "fraud_rate": {"threshold": 0.55, "direction": "above", "severity": "warning"},
    "dispute_rate": {"threshold": 0.15, "direction": "above", "severity": "warning"},
}


def build_report(as_of: date | None = None) -> dict:
    cases = generate_cases()
    change_date = policy_change_date()
    as_of = as_of or max(c.opened for c in cases)
    pre = [c for c in cases if c.policy_era == "pre"]
    post = [c for c in cases if c.policy_era == "post"]

    checks = validation.run_checks(cases)
    root = patterns.root_cause_summary(cases)
    ops_sum = ops.ops_summary(cases, as_of)
    impact = policy.pre_post(pre, post)
    # Treated segment: card-not-present cases hit by step-up auth.
    # Control segment: every other channel, untouched by the policy.
    treated_pre = [c for c in pre if c.channel == "card_not_present"]
    treated_post = [c for c in post if c.channel == "card_not_present"]
    control_pre = [c for c in pre if c.channel != "card_not_present"]
    control_post = [c for c in post if c.channel != "card_not_present"]
    did = policy.difference_in_differences(
        treated_pre, treated_post, control_pre, control_post
    )
    guards = policy.guardrails(pre, post)
    emerging = patterns.emerging_patterns(pre, post)
    link = linkage.linkage_summary(cases)

    dashboard = automation.dashboard_spec("Fraud & Risk Operations", OPS_DASHBOARD_PANELS)
    alerts = automation.check_alerts(
        {
            "sla_attainment": ops_sum["sla"]["attainment"],
            "fraud_rate": root["fraud_rate"],
            "dispute_rate": ops_sum["disputes"]["dispute_rate"],
        },
        ALERT_THRESHOLDS,
    )
    triaged = [automation.triage(c) for c in cases]
    gated = sum(1 for t in triaged if t["human_review_required"])

    return {
        "as_of": as_of.isoformat(),
        "policy_change_date": change_date.isoformat(),
        "cases": len(cases),
        "validation_checks": checks,
        "validation_passed": validation.all_passed(checks),
        "root_cause": root,
        "entity_linkage": {
            "cases": link["cases"],
            "components": link["components"],
            "multi_case_components": link["multi_case_components"],
            "linked_cases": link["linked_cases"],
            "largest_component_size": link["largest_component_size"],
            "ring_candidates": link["ring_candidates"],
            "ring_cases": link["ring_cases"],
            "ring_fraud_loss_usd": link["ring_fraud_loss_usd"],
            "top_ring": link["top_ring"],
        },
        "top_patterns": patterns.top_patterns(cases),
        "emerging_patterns": emerging,
        "ops": ops_sum,
        "policy_impact": impact,
        "policy_did_fraud_rate": did,
        "policy_guardrails": guards,
        "dashboard_spec": dashboard,
        "alerts_fired": alerts,
        "triage": {
            "cases_scored": len(triaged),
            "human_review_required": gated,
            "auto_close_low_risk": sum(
                1 for t in triaged if t["recommended_action"] == "auto_close_low_risk"
            ),
            "route_to_senior_analyst": sum(
                1 for t in triaged if t["recommended_action"] == "route_to_senior_analyst"
            ),
        },
    }


def render_text(report: dict) -> str:
    lines = [
        "Fraud & Risk Operations Analytics — report",
        f"As of {report['as_of']} | policy change {report['policy_change_date']}",
        f"Cases analysed: {report['cases']}",
        "",
        f"Validation checks passed: {report['validation_passed']}",
        "",
        "Root cause:",
        f"  Overall fraud rate: {report['root_cause']['fraud_rate']:.1%}",
        f"  Fraud loss: ${report['root_cause']['fraud_loss_usd']:,.2f}",
        f"  Top pattern: {report['root_cause']['top_pattern']} "
        f"(${report['root_cause']['top_pattern_loss_usd']:,.2f} loss, "
        f"{report['root_cause']['top_pattern_fraud_rate']:.1%} fraud rate)",
        f"  Top channel: {report['root_cause']['top_channel']}",
        "",
        "Entity linkage (shared device / account keys, union-find):",
        f"  Linked cases: {report['entity_linkage']['linked_cases']} of "
        f"{report['entity_linkage']['cases']} in "
        f"{report['entity_linkage']['multi_case_components']} multi-case components; "
        f"largest component {report['entity_linkage']['largest_component_size']} cases",
        f"  Ring candidates (>=4 cases, >=60% fraud): "
        f"{report['entity_linkage']['ring_candidates']} groups, "
        f"{report['entity_linkage']['ring_cases']} cases, "
        f"${report['entity_linkage']['ring_fraud_loss_usd']:,.2f} fraud loss",
        "",
        "Operations:",
        f"  SLA attainment: {report['ops']['sla']['attainment']:.1%} "
        f"({report['ops']['sla']['breaches']} breaches of {report['ops']['sla']['cases']})",
        f"  Throughput: {report['ops']['throughput']['cases_per_day']} cases/day, "
        f"{report['ops']['throughput']['per_handler_per_day']} per handler/day",
        f"  Open backlog: {report['ops']['backlog']['open_cases']} cases, "
        f"{report['ops']['backlog']['overdue']} overdue",
        f"  Dispute rate: {report['ops']['disputes']['dispute_rate']:.1%}",
        "",
        "Policy impact (pre vs post):",
        f"  Fraud rate moved "
        f"{report['policy_impact']['delta']['fraud_rate_pp']:+.2f}pp; "
        f"loss moved ${report['policy_impact']['delta']['fraud_loss_usd']:+,.2f}",
        f"  DiD fraud-rate estimate (CNP treated vs all other channels control): "
        f"{report['policy_did_fraud_rate']['did_estimate']:+.4f}",
        f"  Guardrails passed: "
        f"{sum(1 for g in report['policy_guardrails'] if g['passed'])}/"
        f"{len(report['policy_guardrails'])}",
        "",
        f"Alerts fired: {len(report['alerts_fired'])}",
    ]
    for a in report["alerts_fired"]:
        lines.append(f"  [{a['severity']}] {a['metric']} = {a['value']} (threshold {a['threshold']})")
    lines += [
        "",
        "Triage (LLM-agent-style assistant, human-review gate on):",
        f"  Cases scored: {report['triage']['cases_scored']}",
        f"  Human review required: {report['triage']['human_review_required']}",
        f"  Auto-close low risk: {report['triage']['auto_close_low_risk']}",
        f"  Routed to senior analyst: {report['triage']['route_to_senior_analyst']}",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", default=".", help="directory for report files")
    args = parser.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    report = build_report()
    (out_dir / "ops_report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True), encoding="utf-8"
    )
    (out_dir / "ops_report.txt").write_text(render_text(report), encoding="utf-8")
    print(render_text(report))


if __name__ == "__main__":
    main()
