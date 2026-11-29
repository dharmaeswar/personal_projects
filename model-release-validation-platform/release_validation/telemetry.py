"""Telemetry: Prometheus-format metrics and alert rules for the platform.

Metrics cover eval pass rates, gate verdicts, API validation failures,
and release outcomes. Alert rules fire when a model version regresses or
a release rolls back, so the team sees a bad engine before customers do.
"""

from __future__ import annotations


def render_metrics(eval_reports: list[dict], gate_reports: list[dict],
                   release_statuses: list[dict]) -> str:
    """Render platform metrics in Prometheus exposition format."""
    lines = []
    for report in eval_reports:
        labels = f'model="{report["model_id"]}",version="{report["version"]}"'
        lines.append(f"# HELP model_eval_pass_rate Overall eval pass rate")
        lines.append(f"# TYPE model_eval_pass_rate gauge")
        lines.append(f'model_eval_pass_rate{{{labels}}} {report["overall_pass_rate"]}')
        for workflow, rate in report["workflow_pass_rates"].items():
            lines.append(
                f'model_eval_workflow_pass_rate{{{labels},workflow="{workflow}"}} {rate}')
        lines.append(f'model_eval_failures{{{labels}}} {len(report["failures"])}')
    for report in gate_reports:
        labels = f'model="{report["model_id"]}",version="{report["version"]}"'
        lines.append(f'model_quality_gates_passed{{{labels}}} {1 if report["passed"] else 0}')
        lines.append(f'model_quality_gates_failed{{{labels}}} {len(report["failed_gates"])}')
    for status in release_statuses:
        labels = f'model="{status["model_id"]}",version="{status["version"]}"'
        lines.append(f'model_release_in_production{{{labels}}} {1 if status["in_production"] else 0}')
        lines.append(f'model_release_rolled_back{{{labels}}} {1 if status["rolled_back"] else 0}')
    return "\n".join(lines) + "\n"


def evaluate_alerts(eval_reports: list[dict], release_statuses: list[dict],
                    pass_rate_threshold: float = 0.90) -> list[dict]:
    """Evaluate alert rules. Returns the alerts that fire, each with a reason."""
    alerts = []
    for report in eval_reports:
        if report["overall_pass_rate"] < pass_rate_threshold:
            alerts.append({
                "alert": "ModelEvalPassRateLow",
                "severity": "critical",
                "model": report["model_id"],
                "version": report["version"],
                "detail": f"overall pass rate {report['overall_pass_rate']:.2%} "
                          f"below {pass_rate_threshold:.0%} threshold",
            })
        for failure in report["failures"]:
            if failure["workflow"] == "safety":
                alerts.append({
                    "alert": "SafetyEvalFailure",
                    "severity": "critical",
                    "model": report["model_id"],
                    "version": report["version"],
                    "detail": f"safety case {failure['case_id']}: {failure['reason']}",
                })
    for status in release_statuses:
        if status["rolled_back"]:
            alerts.append({
                "alert": "ReleaseRolledBack",
                "severity": "warning",
                "model": status["model_id"],
                "version": status["version"],
                "detail": "release rolled back after a failed quality gate",
            })
    return alerts
