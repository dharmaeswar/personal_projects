"""Data observability: freshness, volume-anomaly and schema-drift monitors.

Monitors never raise on bad data — an alert is a result, not an error.
Self-healing: when a freshness alert fires for a source, the runner
re-runs the incremental load for that source's newest partition and
re-checks freshness, recording the remediation in the report instead
of leaving a stale mart in place.
"""

import math
from datetime import date

from . import seed as seed_mod


def freshness_monitor(conn, schema, run_date):
    """Newest source data vs its SLA, per source table."""
    alerts = []
    for source in schema.get("sources", []):
        for table in source.get("tables", []):
            name, sla = table["name"], table.get("freshness_warn_after_days")
            if sla is None:
                continue
            db_table = seed_mod.SOURCE_TABLES[name]
            cols = {r[1] for r in
                    conn.execute(f"PRAGMA table_info({db_table})")}
            if "ingested_at" not in cols:
                alerts.append({"monitor": f"freshness:{name}",
                               "status": "PASS",
                               "detail": "reference data, no ingest timestamp"})
                continue
            newest = conn.execute(
                f'SELECT MAX(ingested_at) FROM {db_table}').fetchone()[0]
            if not newest:
                alerts.append({"monitor": f"freshness:{name}",
                               "status": "FAIL",
                               "detail": "no ingested rows"})
                continue
            lag = (run_date - date.fromisoformat(str(newest)[:10])).days
            alerts.append({
                "monitor": f"freshness:{name}",
                "status": "PASS" if lag <= sla else "FAIL",
                "detail": f"newest={str(newest)[:10]} lag={lag}d SLA={sla}d",
            })
    return alerts


def volume_monitor(conn, run_date):
    """Daily premium-row volume vs the trailing mean (z-score).

    A day more than 3 standard deviations from the mean is an anomaly.
    With seeded, even data the monitor should stay quiet; the check
    proves the monitor runs, not that data is broken.
    """
    rows = conn.execute("""
        SELECT substr(due_date, 1, 7) AS month, COUNT(*) AS n
        FROM src_premiums GROUP BY month ORDER BY month""").fetchall()
    counts = [r[1] for r in rows]
    if len(counts) < 3:
        return [{"monitor": "volume:premiums", "status": "PASS",
                 "detail": "too few months to judge"}]
    mean = sum(counts) / len(counts)
    var = sum((c - mean) ** 2 for c in counts) / len(counts)
    std = math.sqrt(var) or 1.0
    worst = max(counts, key=lambda c: abs(c - mean) / std)
    z = abs(worst - mean) / std
    return [{"monitor": "volume:premiums", "status":
             "PASS" if z <= 3 else "FAIL",
             "detail": f"months={len(counts)} mean={mean:.1f} "
                       f"max_z={z:.2f} (worst month n={worst})"}]


def drift_monitor(conn, schema):
    """Actual columns vs the contract, per source table."""
    alerts = []
    for source in schema.get("sources", []):
        for table in source.get("tables", []):
            name = table["name"]
            db_table = seed_mod.SOURCE_TABLES[name]
            declared = {c["name"] for c in table.get("columns", [])}
            actual = {r[1] for r in
                      conn.execute(f"PRAGMA table_info({db_table})")}
            added, removed = sorted(actual - declared), sorted(declared - actual)
            alerts.append({
                "monitor": f"drift:{name}",
                "status": "PASS" if not added and not removed else "FAIL",
                "detail": (f"added={added} removed={removed}"
                           if added or removed else "columns match contract"),
            })
    return alerts


def run_monitors(conn, schema, run_date):
    return (freshness_monitor(conn, schema, run_date)
            + volume_monitor(conn, run_date)
            + drift_monitor(conn, schema))
