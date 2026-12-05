"""Bronze ingest: quarantine, idempotent replay, checkpoint."""
from __future__ import annotations

from title_lakehouse import generate as gen
from title_lakehouse import ingest as ing


def test_orders_quarantine(tmp_path):
    feeds = gen.generate()
    res = ing.ingest_batch("orders", feeds["orders_day1"], "orders_day1.csv",
                           tmp_path, "2026-11-16")
    assert res["rows_written"] == 60
    assert res["rows_quarantined"] == 4
    assert res["quarantine_reasons"] == {
        "missing_parcel_id": 2, "non_positive_loan_amount": 1, "duplicate_row": 1}


def test_replay_is_skipped(tmp_path):
    feeds = gen.generate()
    first = ing.ingest_batch("orders", feeds["orders_day1"], "orders_day1.csv",
                             tmp_path, "2026-11-16")
    second = ing.ingest_batch("orders", feeds["orders_day1"], "orders_day1.csv",
                              tmp_path, "2026-11-16")
    assert first["skipped"] is False
    assert second["skipped"] is True
    assert second["rows_written"] == 0


def test_recordings_referential_quarantine(run):
    # 2 ghost recordings (unknown order) + 1 recording for T-10011, the order
    # cancelled by the day-2 CDC delete, which is no longer a known order.
    assert run["summary"]["silver"]["fact_recording_quarantined"] == 3
    assert run["summary"]["silver"]["fact_recording_rows"] == 39
