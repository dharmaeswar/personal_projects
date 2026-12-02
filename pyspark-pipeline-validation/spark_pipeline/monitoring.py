"""Production monitoring and alerting for pipeline runs.

Mirrors what a Spark production job wires into log aggregation and
alerting (Spark event logs + a monitoring sink): every stage writes a
run-log record, the records are aggregated into one summary, and
threshold rules raise alerts the on-call engineer can act on.

Nothing here invents a run: `aggregate_run_logs` works only on the
records it is given, and the runner builds its record from the real
pipeline run it just measured (wall-clock duration, real row counts).
"""
from collections import defaultdict

DEFAULT_QUARANTINE_RATE_WARN = 0.05
DEFAULT_DURATION_SLA_S = 600


def aggregate_run_logs(run_logs):
    """Aggregate run-log records into one summary.

    Each record is a dict: run_id, stage, status ("SUCCESS" or "FAILED"),
    duration_s, rows_in, rows_out, rows_quarantined, started_at.
    Returns a summary dict with totals, rates, and a per-stage breakdown.
    """
    logs = list(run_logs)
    total = len(logs)
    failed = sum(1 for r in logs if r.get("status") != "SUCCESS")
    rows_in = sum(int(r.get("rows_in", 0)) for r in logs)
    rows_out = sum(int(r.get("rows_out", 0)) for r in logs)
    rows_quarantined = sum(int(r.get("rows_quarantined", 0)) for r in logs)
    durations = [float(r["duration_s"]) for r in logs if r.get("duration_s") is not None]

    stages = {}
    by_stage = defaultdict(list)
    for r in logs:
        by_stage[r.get("stage", "unknown")].append(r)
    for stage, rows in sorted(by_stage.items()):
        stages[stage] = {
            "runs": len(rows),
            "failed": sum(1 for r in rows if r.get("status") != "SUCCESS"),
            "rows_in": sum(int(r.get("rows_in", 0)) for r in rows),
            "rows_out": sum(int(r.get("rows_out", 0)) for r in rows),
            "rows_quarantined": sum(int(r.get("rows_quarantined", 0)) for r in rows),
        }

    return {
        "total_runs": total,
        "failed_runs": failed,
        "success_rate": round((total - failed) / total, 4) if total else 0.0,
        "avg_duration_s": round(sum(durations) / len(durations), 2) if durations else 0.0,
        "max_duration_s": round(max(durations), 2) if durations else 0.0,
        "total_rows_in": rows_in,
        "total_rows_out": rows_out,
        "total_rows_quarantined": rows_quarantined,
        "quarantine_rate": round(rows_quarantined / rows_in, 4) if rows_in else 0.0,
        "stages": stages,
    }


def evaluate_alerts(summary, reconciliation_passed, thresholds=None):
    """Evaluate alert rules against an aggregated summary.

    Returns a list of alert dicts: severity ("CRITICAL" or "WARN"),
    rule, and a human-readable message. An empty list means no alert.
    """
    thresholds = thresholds or {}
    quarantine_warn = thresholds.get("quarantine_rate_warn", DEFAULT_QUARANTINE_RATE_WARN)
    duration_sla = thresholds.get("duration_sla_s", DEFAULT_DURATION_SLA_S)
    alerts = []

    if summary["failed_runs"] > 0:
        alerts.append({
            "severity": "CRITICAL",
            "rule": "stage_failed",
            "message": f"{summary['failed_runs']} of {summary['total_runs']} runs failed",
        })
    if not reconciliation_passed:
        alerts.append({
            "severity": "CRITICAL",
            "rule": "reconciliation_failed",
            "message": "gold aggregates do not reconcile to the cleansed layer",
        })
    if summary["total_runs"] > 0 and summary["total_rows_out"] == 0:
        alerts.append({
            "severity": "CRITICAL",
            "rule": "no_rows_loaded",
            "message": "pipeline runs finished but loaded zero rows",
        })
    if summary["quarantine_rate"] > quarantine_warn:
        alerts.append({
            "severity": "WARN",
            "rule": "quarantine_rate_high",
            "message": (
                f"quarantine rate {summary['quarantine_rate']:.1%} "
                f"is above the {quarantine_warn:.0%} threshold "
                f"({summary['total_rows_quarantined']} of "
                f"{summary['total_rows_in']} rows quarantined)"
            ),
        })
    if summary["max_duration_s"] > duration_sla:
        alerts.append({
            "severity": "WARN",
            "rule": "duration_sla_breach",
            "message": (
                f"slowest run took {summary['max_duration_s']}s, "
                f"over the {duration_sla}s SLA"
            ),
        })
    return alerts


def render_monitoring_report(summary, alerts):
    """Render the aggregated summary and any alerts as plain text."""
    lines = [
        "PIPELINE MONITORING REPORT",
        f"runs={summary['total_runs']} failed={summary['failed_runs']} "
        f"success_rate={summary['success_rate']:.1%}",
        f"rows_in={summary['total_rows_in']} rows_out={summary['total_rows_out']} "
        f"quarantined={summary['total_rows_quarantined']} "
        f"quarantine_rate={summary['quarantine_rate']:.1%}",
        f"avg_duration_s={summary['avg_duration_s']} max_duration_s={summary['max_duration_s']}",
        "per-stage:",
    ]
    for stage, s in summary["stages"].items():
        lines.append(
            f"  {stage}: runs={s['runs']} failed={s['failed']} "
            f"rows_in={s['rows_in']} rows_out={s['rows_out']} "
            f"quarantined={s['rows_quarantined']}"
        )
    lines.append(f"alerts={len(alerts)}")
    for a in alerts:
        lines.append(f"  [{a['severity']}] {a['rule']}: {a['message']}")
    if not alerts:
        lines.append("  none — all rules pass")
    return "\n".join(lines) + "\n"
