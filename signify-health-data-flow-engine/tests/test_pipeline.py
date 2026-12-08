import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dataflow import pipeline  # noqa: E402

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def test_full_run_reconciles():
    manifest = pipeline.run(DATA_DIR, run_id="test-run")
    assert manifest["metrics"]["source_rows"] == 30
    assert manifest["metrics"]["loaded"] == 24
    assert len(manifest["quarantined"]) == 6
    assert manifest["metrics"]["dlq"] == 0
    assert manifest["reconciliation"]["balanced"] is True
    assert manifest["metrics"]["rest_retries"] == 1
    assert manifest["alerts"] == []
    assert manifest["lag"] == 0


def test_full_run_per_patient_counts():
    manifest = pipeline.run(DATA_DIR, run_id="test-run-2")
    counts = {(c["patient_id"], c["record_type"]): c["count"]
              for c in manifest["per_patient_counts"]}
    assert counts[("PAT-101", "vital")] == 2
    assert counts[("PAT-102", "vital")] == 2
    assert counts[("PAT-201", "vital")] == 1
    assert counts[("PAT-301", "encounter")] == 1
    assert sum(counts.values()) == 24


def test_full_run_quarantine_reasons_named():
    manifest = pipeline.run(DATA_DIR, run_id="test-run-3")
    reasons = sorted({rule for q in manifest["quarantined"] for rule in q["failed_rules"]})
    assert "value_in_range" in reasons
    assert "no_duplicate_record_id" in reasons
    assert "code_known" in reasons
    assert "patient_id_present" in reasons
    assert "recorded_at_present" in reasons
