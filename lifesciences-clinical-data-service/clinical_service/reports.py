"""Reconciliation and exports: Python aggregates vs SQL aggregates.

The run fails (non-zero exit / raised error) on any mismatch, so a bad
query or a bad load can never silently ship a wrong report.
"""

import csv
import os

from . import store as store_mod
from .validation import quarantine_summary


def reconcile(conn, tolerance=1e-9):
    """Compare SQL vs Python lab means per study. Returns mismatch list."""
    mismatches = []
    for study_id, _, _ in store_mod.STUDIES:
        sql = store_mod.lab_means_sql(conn, study_id)
        py = store_mod.lab_means_python(conn, study_id)
        for code in set(sql) | set(py):
            if code not in sql or code not in py or sql[code][1] != py[code][1] \
                    or abs(sql[code][0] - py[code][0]) > tolerance:
                mismatches.append((study_id, code, sql.get(code), py.get(code)))
    return mismatches


def export_reports(conn, out_dir):
    """Write per-study lab-summary CSVs and a run summary text file."""
    os.makedirs(out_dir, exist_ok=True)
    for study_id, area, phase in store_mod.STUDIES:
        means = store_mod.lab_means_sql(conn, study_id)
        path = os.path.join(out_dir, f"{study_id.lower()}_lab_summary.csv")
        with open(path, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["lab_code", "mean_value", "n"])
            for code, (mean, n) in sorted(means.items()):
                writer.writerow([code, f"{mean:.4f}", n])
    summary = os.path.join(out_dir, "run_summary.txt")
    counts = {
        table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in ("studies", "subjects", "visits", "lab_results", "quarantine")
    }
    with open(summary, "w") as f:
        f.write("Life Sciences Clinical Data Service — run summary\n")
        for key, value in counts.items():
            f.write(f"{key}: {value}\n")
        f.write(f"quarantine by rule: {quarantine_summary(conn)}\n")
        f.write(f"reconciliation mismatches: {len(reconcile(conn))}\n")
    return summary
