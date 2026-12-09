"""Data-quality monitoring: source-to-target reconciliation plus
anomaly detection on daily metric series.

This is the monitoring layer the Analytics Engineer role owns: after
every load, each source is reconciled against the warehouse it fed
(row counts and amount totals must match exactly), and each daily
metric series is checked against its own recent history so a broken
feed or a sudden spike is caught before a dashboard ships it.
An alert is recorded, never silently swallowed.
"""
from __future__ import annotations

import math

# (name, description, source_sql, target_sql, tolerance)
# Each pair must agree exactly (tolerance 0.01 on money) or the
# reconciliation fails and the load is flagged, not shipped.
RECONCILIATIONS = [
    ("opportunity_rows",
     "Salesforce opportunity rows in staging vs current dim_opportunity rows",
     "SELECT COUNT(*) FROM stg_opportunity",
     "SELECT COUNT(*) FROM dim_opportunity WHERE is_current = 1", 0.0),
    ("opportunity_amount",
     "Salesforce opportunity amount total vs fact_pipeline amount total",
     "SELECT COALESCE(SUM(amount_usd), 0) FROM stg_opportunity",
     "SELECT COALESCE(SUM(amount_usd), 0) FROM fact_pipeline", 0.01),
    ("paid_invoice_amount",
     "billing paid-invoice total vs fact_revenue total",
     "SELECT COALESCE(SUM(amount_usd), 0) FROM stg_invoice WHERE status = 'paid'",
     "SELECT COALESCE(SUM(amount_usd), 0) FROM fact_revenue", 0.01),
    ("usage_event_rows",
     "Amplitude usage events in staging vs fact_product_usage event count",
     "SELECT COUNT(*) FROM stg_usage_event",
     "SELECT COALESCE(SUM(event_count), 0) FROM fact_product_usage", 0.0),
    ("usage_tokens",
     "Amplitude token total vs fact_product_usage token total",
     "SELECT COALESCE(SUM(tokens), 0) FROM stg_usage_event",
     "SELECT COALESCE(SUM(tokens), 0) FROM fact_product_usage", 0.0),
]

MIN_HISTORY = 3
DEFAULT_WINDOW = 5
DEFAULT_Z_THRESHOLD = 3.0


def reconcile_source_to_target(conn):
    """Return a list of {check, description, source_value, target_value,
    delta, passed} dicts, one per reconciliation rule."""
    results = []
    for name, description, source_sql, target_sql, tolerance in RECONCILIATIONS:
        source_value = conn.execute(source_sql).fetchone()[0]
        target_value = conn.execute(target_sql).fetchone()[0]
        delta = float(source_value) - float(target_value)
        results.append({"check": name, "description": description,
                        "source_value": source_value,
                        "target_value": target_value,
                        "delta": round(delta, 2),
                        "passed": abs(delta) <= tolerance})
    return results


def detect_anomalies(series, window=DEFAULT_WINDOW,
                     z_threshold=DEFAULT_Z_THRESHOLD):
    """Flag points that break from their own recent history.

    series is a list of (label, value) in time order. Each point from
    index MIN_HISTORY on is compared with the mean and standard
    deviation of the previous `window` points; |z| >= z_threshold is
    an alert. Returns a list of alert dicts (empty when nothing is
    anomalous). A flat baseline (std 0) only alerts when the value
    actually moves.
    """
    alerts = []
    values = [float(v) for _, v in series]
    for i in range(MIN_HISTORY, len(values)):
        history = values[max(0, i - window):i]
        mean = sum(history) / len(history)
        var = sum((x - mean) ** 2 for x in history) / len(history)
        std = math.sqrt(var)
        value = values[i]
        if std == 0:
            z = 0.0 if value == mean else float("inf")
        else:
            z = (value - mean) / std
        if abs(z) >= z_threshold:
            alerts.append({"label": series[i][0], "value": value,
                           "baseline_mean": round(mean, 2),
                           "baseline_std": round(std, 2),
                           "z_score": round(z, 2) if math.isfinite(z) else "inf",
                           "severity": "critical" if abs(z) >= 5 else "warning"})
    return alerts


def daily_series(conn, kind):
    """Daily (label, value) series for anomaly detection.

    kind 'invoice' -> paid invoice amount per invoice_date.
    kind 'opportunity' -> new opportunities per created_date.
    kind 'usage' -> product-usage tokens per event_date.
    """
    queries = {
        "invoice": ("SELECT invoice_date, SUM(amount_usd) FROM stg_invoice "
                    "WHERE status = 'paid' GROUP BY invoice_date ORDER BY invoice_date"),
        "opportunity": ("SELECT created_date, COUNT(*) FROM stg_opportunity "
                        "GROUP BY created_date ORDER BY created_date"),
        "usage": ("SELECT event_date, SUM(tokens) FROM stg_usage_event "
                  "GROUP BY event_date ORDER BY event_date"),
    }
    if kind not in queries:
        raise KeyError(f"unknown series kind: {kind!r} — use invoice, opportunity or usage")
    return [(label, float(value)) for label, value in conn.execute(queries[kind])]


def run_monitoring(conn):
    """Run the full monitoring pass: reconciliation plus anomaly
    detection on every daily series. Returns a dict with the
    reconciliation results, the anomaly alerts, and an overall pass
    flag (True only when every reconciliation passes and no critical
    alert fired)."""
    reconciliation = reconcile_source_to_target(conn)
    anomalies = []
    for kind in ("invoice", "opportunity", "usage"):
        series = daily_series(conn, kind)
        for alert in detect_anomalies(series):
            alert["series"] = kind
            anomalies.append(alert)
    critical = [a for a in anomalies if a["severity"] == "critical"]
    passed = all(r["passed"] for r in reconciliation) and not critical
    return {"reconciliation": reconciliation, "anomalies": anomalies,
            "alert_count": len(anomalies), "passed": passed}
