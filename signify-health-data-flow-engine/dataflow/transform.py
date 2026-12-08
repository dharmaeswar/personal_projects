"""SQL-backed store and reconciliation.

SQLite stands in for Postgres (PostGres is the JD's first named
store). Canonical records land in one table grained by natural key
(patient_id, record_type, code, recorded_at) so re-runs are
idempotent; every load writes a load-log row and a reconciliation
report (source rows vs loaded vs quarantined).
"""

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS ehr_records (
    patient_id TEXT NOT NULL,
    record_type TEXT NOT NULL,
    code TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    value REAL NOT NULL,
    unit TEXT NOT NULL,
    source TEXT NOT NULL,
    PRIMARY KEY (patient_id, record_type, code, recorded_at)
);
CREATE TABLE IF NOT EXISTS load_log (
    run_id TEXT NOT NULL,
    source_rows INTEGER NOT NULL,
    loaded INTEGER NOT NULL,
    quarantined INTEGER NOT NULL,
    dlq INTEGER NOT NULL
);
"""


def connect(path=":memory:"):
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


def load_records(conn, records, source):
    """Insert canonical records; duplicates are ignored (idempotent).

    Returns the number of newly inserted rows.
    """
    cursor = conn.cursor()
    inserted = 0
    for record in records:
        cursor.execute(
            "INSERT OR IGNORE INTO ehr_records "
            "(patient_id, record_type, code, recorded_at, value, unit, source) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                record["patient_id"],
                record["record_type"],
                record["code"],
                record["recorded_at"],
                record["value"],
                record["unit"],
                source,
            ),
        )
        inserted += cursor.rowcount
    conn.commit()
    return inserted


def per_patient_counts(conn):
    """SQL aggregate: record counts per patient, by record type."""
    cursor = conn.cursor()
    cursor.execute(
        "SELECT patient_id, record_type, COUNT(*) FROM ehr_records "
        "GROUP BY patient_id, record_type ORDER BY patient_id, record_type"
    )
    return cursor.fetchall()


def log_run(conn, run_id, source_rows, loaded, quarantined, dlq):
    conn.execute(
        "INSERT INTO load_log (run_id, source_rows, loaded, quarantined, dlq) "
        "VALUES (?, ?, ?, ?, ?)",
        (run_id, source_rows, loaded, quarantined, dlq),
    )
    conn.commit()


def reconcile(source_rows, loaded, quarantined, dlq):
    """Reconciliation: every source row is loaded, quarantined, or DLQ'd."""
    return {
        "source_rows": source_rows,
        "loaded": loaded,
        "quarantined": quarantined,
        "dlq": dlq,
        "balanced": source_rows == loaded + quarantined + dlq,
    }
