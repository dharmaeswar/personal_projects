"""Tests for the store: orders, dedupe, quarantine, incidents."""

from mvr_records.normalize import normalize
from mvr_records.providers import ProviderRecord
from mvr_records.store import Store
from mvr_records.validate import quarantine


def test_save_record_dedupes_by_fingerprint():
    store = Store()
    store.create_order("O1", "NY1234567", "Alice Johnson")
    rec = normalize(ProviderRecord("state-dmv-a", "NY1234567", "Alice Johnson",
                                   "1990-03-14", "SPD-15", "2024-01-22", "ACTIVE"))
    assert store.save_record("O1", rec) is True
    assert store.save_record("O1", rec) is False  # duplicate fingerprint
    assert len(store.records_for("O1")) == 1


def test_records_for_only_returns_this_order():
    store = Store()
    store.create_order("O1", "NY1234567", "Alice Johnson")
    store.create_order("O2", "CA9876543", "Bob Martinez")
    rec = normalize(ProviderRecord("state-dmv-a", "NY1234567", "Alice Johnson",
                                   "1990-03-14", "SPD-15", "2024-01-22", "ACTIVE"))
    store.save_record("O1", rec)
    assert store.records_for("O2") == []
    assert len(store.records_for("O1")) == 1


def test_quarantine_round_trip():
    store = Store()
    store.create_order("O1", "TX5551212", "Carol Lee")
    rec = normalize(ProviderRecord("state-dmv-b", "TX5551212", "Carol Lee",
                                   "1995-07-30", "ZZZ-99", "2024-05-17", "Active"))
    store.save_quarantine("O1", quarantine(rec, ["unknown violation code ZZZ-99"]))
    got = store.quarantine_for("O1")
    assert len(got) == 1
    assert "unknown violation code" in got[0]["reason"]


def test_incident_round_trip():
    store = Store()
    store.create_order("O1", "NY1234567", "Alice Johnson")
    store.log_incident("O1", "provider failed", "timeout persisted")
    got = store.incidents_for("O1")
    assert len(got) == 1
    assert got[0]["root_cause"] == "timeout persisted"


def test_order_status_moves_to_complete():
    store = Store()
    store.create_order("O1", "NY1234567", "Alice Johnson")
    store.set_order_status("O1", "COMPLETE")
    row = store.conn.execute(
        "SELECT status FROM orders WHERE order_id = 'O1'").fetchone()
    assert row[0] == "COMPLETE"
