import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dataflow import transform  # noqa: E402


def sample():
    return [
        {"patient_id": "PAT-1", "record_type": "vital", "code": "temperature",
         "recorded_at": "t1", "value": 37.0, "unit": "C"},
        {"patient_id": "PAT-1", "record_type": "lab", "code": "hemoglobin",
         "recorded_at": "t2", "value": 13.5, "unit": "g/dL"},
        {"patient_id": "PAT-2", "record_type": "vital", "code": "heart_rate",
         "recorded_at": "t3", "value": 72.0, "unit": "bpm"},
    ]


def test_load_and_idempotent_rerun():
    conn = transform.connect()
    assert transform.load_records(conn, sample(), "test") == 3
    assert transform.load_records(conn, sample(), "test") == 0


def test_per_patient_counts():
    conn = transform.connect()
    transform.load_records(conn, sample(), "test")
    assert transform.per_patient_counts(conn) == [
        ("PAT-1", "lab", 1),
        ("PAT-1", "vital", 1),
        ("PAT-2", "vital", 1),
    ]


def test_reconcile_balanced_and_unbalanced():
    assert transform.reconcile(30, 24, 6, 0)["balanced"] is True
    assert transform.reconcile(30, 23, 6, 0)["balanced"] is False


def test_log_run_persists():
    conn = transform.connect()
    transform.log_run(conn, "run-1", 30, 24, 6, 0)
    rows = conn.execute("SELECT run_id, source_rows, loaded FROM load_log").fetchall()
    assert rows == [("run-1", 30, 24)]
