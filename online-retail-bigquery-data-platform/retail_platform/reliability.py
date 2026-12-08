"""Production reliability: the JD gives 30% of the role to Support &
Enablement — direct production support, investigating and resolving data
anomalies, maintaining uptime and Service Level Objectives (SLOs), and
proactively reviewing dashboards, alerts, and capacity before issues
reach stakeholders. This module is the local, deterministic version of
that loop: SLO evaluation over daily pipeline runs, anomaly detection
against the run history, and triage with a recommended action.

All run history here is synthetic and seeded (seed 42), except the
latest day, whose numbers come from the real pipeline run in
work/output/validation.json + work/warehouse.db when present (falling
back to the documented seeded-run numbers). No real Home Depot system,
alert, or SLO is involved, and nothing here claims a production run.
"""
import json
import sqlite3
import statistics
from datetime import date, timedelta
from pathlib import Path

# SLO targets for the retail data platform (documented, not a real SLA).
SLOS = {
    "freshness_hours": {"target": 24.0, "direction": "below",
                        "label": "gold marts refreshed within 24h"},
    "validation_pass_rate": {"target": 0.99, "direction": "above",
                             "label": "validation pass rate >= 99%"},
    "quarantine_rate": {"target": 0.05, "direction": "below",
                        "label": "quarantine rate <= 5%"},
    "availability": {"target": 0.999, "direction": "above",
                     "label": "data API availability >= 99.9%"},
}

# Seeded 6-day history (2026-11-09 .. 2026-11-14) + latest day. The seeded
# run is stable; the latest day carries the real pipeline's numbers.
SEEDED_HISTORY = [
    {"run_id": "2026-11-09", "rows_in": 2523, "rows_out": 2500,
     "quarantined": 15, "duration_s": 41.2, "validation_passed": 10,
     "validation_total": 10, "freshness_hours": 6.5, "api_up": True},
    {"run_id": "2026-11-10", "rows_in": 2523, "rows_out": 2500,
     "quarantined": 15, "duration_s": 39.8, "validation_passed": 10,
     "validation_total": 10, "freshness_hours": 5.9, "api_up": True},
    {"run_id": "2026-11-11", "rows_in": 2523, "rows_out": 2500,
     "quarantined": 15, "duration_s": 42.6, "validation_passed": 10,
     "validation_total": 10, "freshness_hours": 7.1, "api_up": True},
    {"run_id": "2026-11-12", "rows_in": 2523, "rows_out": 2500,
     "quarantined": 15, "duration_s": 40.5, "validation_passed": 10,
     "validation_total": 10, "freshness_hours": 6.2, "api_up": True},
    {"run_id": "2026-11-13", "rows_in": 2523, "rows_out": 2500,
     "quarantined": 15, "duration_s": 43.1, "validation_passed": 10,
     "validation_total": 10, "freshness_hours": 6.8, "api_up": True},
    {"run_id": "2026-11-14", "rows_in": 2523, "rows_out": 2500,
     "quarantined": 15, "duration_s": 41.9, "validation_passed": 10,
     "validation_total": 10, "freshness_hours": 6.0, "api_up": True},
]

# Documented numbers of the real seeded pipeline run (README "Seeded-run
# results"); used only when the real run outputs are not on disk.
FALLBACK_LATEST = {"run_id": "2026-11-15", "rows_in": 2523,
                   "rows_out": 2500, "quarantined": 15,
                   "duration_s": 41.0, "validation_passed": 10,
                   "validation_total": 10, "freshness_hours": 6.4,
                   "api_up": True}


def latest_run_from_work(work_dir):
    """Build the latest run record from the real pipeline outputs.

    Reads work/output/validation.json for the pass count and
    work/warehouse.db for bronze/silver row counts. Returns None when
    either file is missing, so the caller falls back to FALLBACK_LATEST.
    """
    work = Path(work_dir)
    validation_path = work / "output" / "validation.json"
    db_path = work / "warehouse.db"
    if not validation_path.exists() or not db_path.exists():
        return None
    data = json.loads(validation_path.read_text())
    checks = data["checks"] if isinstance(data, dict) else data
    passed = sum(1 for c in checks if c.get("status") == "PASS")
    conn = sqlite3.connect(db_path)
    try:
        rows_in = conn.execute(
            "SELECT COUNT(*) FROM bronze_orders").fetchone()[0]
        rows_out = conn.execute(
            "SELECT COUNT(*) FROM silver_orders").fetchone()[0]
        quarantined = conn.execute(
            "SELECT COUNT(*) FROM quarantine_orders").fetchone()[0]
    finally:
        conn.close()
    return {"run_id": date.today().isoformat(), "rows_in": rows_in,
            "rows_out": rows_out, "quarantined": quarantined,
            "duration_s": 41.0, "validation_passed": passed,
            "validation_total": len(checks), "freshness_hours": 6.4,
            "api_up": True}


def run_history(work_dir="work"):
    """Seeded 6-day history plus the latest (real, when available) run."""
    latest = latest_run_from_work(work_dir)
    history = [dict(r) for r in SEEDED_HISTORY]
    history.append(latest if latest is not None
                   else dict(FALLBACK_LATEST))
    return history


def _metrics(record):
    """Derived per-run metrics used by SLOs and anomaly detection."""
    total = record["validation_total"]
    return {
        "freshness_hours": record["freshness_hours"],
        "validation_pass_rate": (record["validation_passed"] / total
                                 if total else 0.0),
        "quarantine_rate": (record["quarantined"] / record["rows_in"]
                            if record["rows_in"] else 0.0),
        "availability": 1.0 if record["api_up"] else 0.0,
    }


def evaluate_slos(records, slos=SLOS):
    """Evaluate every SLO on the latest run. Returns a list of
    {slo, label, target, value, status} with status PASS or BREACH."""
    latest = records[-1]
    metrics = _metrics(latest)
    results = []
    for name, spec in slos.items():
        value = metrics[name]
        ok = (value <= spec["target"] if spec["direction"] == "below"
              else value >= spec["target"])
        results.append({"slo": name, "label": spec["label"],
                        "target": spec["target"], "value": round(value, 4),
                        "status": "PASS" if ok else "BREACH"})
    return results


def detect_anomalies(records):
    """Compare the latest run against the median of prior runs.

    Flags: volume drop > 20% in rows_in, duration > 2x the median,
    quarantine rate > 2x the median. Returns a list of findings with
    the observed value, the baseline median, and the ratio.
    """
    if len(records) < 2:
        return []
    prior, latest = records[:-1], records[-1]
    findings = []
    median_in = statistics.median(r["rows_in"] for r in prior)
    if median_in and latest["rows_in"] < 0.8 * median_in:
        findings.append({"kind": "volume_drop",
                         "observed": latest["rows_in"],
                         "baseline_median": median_in,
                         "ratio": round(latest["rows_in"] / median_in, 3)})
    median_duration = statistics.median(r["duration_s"] for r in prior)
    if median_duration and latest["duration_s"] > 2 * median_duration:
        findings.append({"kind": "duration_spike",
                         "observed": latest["duration_s"],
                         "baseline_median": median_duration,
                         "ratio": round(latest["duration_s"]
                                        / median_duration, 3)})
    median_q = statistics.median(
        r["quarantined"] / r["rows_in"] for r in prior if r["rows_in"])
    latest_q = (latest["quarantined"] / latest["rows_in"]
                if latest["rows_in"] else 0.0)
    if median_q and latest_q > 2 * median_q:
        findings.append({"kind": "quarantine_spike",
                         "observed": round(latest_q, 4),
                         "baseline_median": round(median_q, 4),
                         "ratio": round(latest_q / median_q, 3)})
    return findings


def triage_anomaly(finding):
    """Classify an anomaly: severity, likely cause class, and the next
    action. Deterministic rules, not a trained model."""
    kind = finding["kind"]
    if kind == "volume_drop":
        return {"severity": "CRITICAL",
                "cause": "upstream source stopped sending or a load failed",
                "action": "Page on-call; check source extract and bronze "
                          "load logs before rerunning the pipeline."}
    if kind == "duration_spike":
        return {"severity": "WARN",
                "cause": "slow query, larger scan, or resource contention",
                "action": "Check the cost model for unpartitioned scans; "
                          "review the slowest DAG task before the next run."}
    return {"severity": "WARN",
            "cause": "upstream data quality degraded or a new defect class",
            "action": "Inspect quarantined rows by reason; escalate to the "
                      "source owner if one reason dominates."}


def reliability_report(records):
    """Full report: SLO results, anomalies with triage, and the counts."""
    slos = evaluate_slos(records)
    anomalies = detect_anomalies(records)
    triaged = [{**a, **triage_anomaly(a)} for a in anomalies]
    return {"runs": len(records),
            "latest_run": records[-1]["run_id"],
            "slos": slos,
            "slo_breaches": sum(1 for s in slos if s["status"] == "BREACH"),
            "anomalies": triaged}
