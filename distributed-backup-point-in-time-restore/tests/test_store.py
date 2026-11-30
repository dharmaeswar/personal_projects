import copy

import pytest

from backup_engine.store import DocumentStore, StoreError, entry_checksum


def test_insert_and_get_round_trip():
    store = DocumentStore()
    store.insert("orders", "o1", {"amount": 42.5, "status": "placed"})
    doc = store.get("orders", "o1")
    assert doc["amount"] == 42.5
    assert doc["_id"] == "o1"


def test_get_returns_copy_not_live_reference():
    store = DocumentStore()
    store.insert("orders", "o1", {"amount": 1})
    doc = store.get("orders", "o1")
    doc["amount"] = 999
    assert store.get("orders", "o1")["amount"] == 1


def test_get_missing_document_returns_none():
    assert DocumentStore().get("orders", "nope") is None


def test_duplicate_insert_raises():
    store = DocumentStore()
    store.insert("orders", "o1", {"amount": 1})
    with pytest.raises(StoreError):
        store.insert("orders", "o1", {"amount": 2})


def test_update_applies_fields_and_keeps_rest():
    store = DocumentStore()
    store.insert("orders", "o1", {"amount": 1, "status": "placed"})
    store.update("orders", "o1", {"status": "shipped"})
    doc = store.get("orders", "o1")
    assert doc["status"] == "shipped"
    assert doc["amount"] == 1


def test_update_missing_document_raises():
    with pytest.raises(StoreError):
        DocumentStore().update("orders", "o1", {"status": "shipped"})


def test_delete_removes_document():
    store = DocumentStore()
    store.insert("orders", "o1", {"amount": 1})
    store.delete("orders", "o1")
    assert store.get("orders", "o1") is None
    assert store.doc_count() == 0


def test_delete_missing_document_raises():
    with pytest.raises(StoreError):
        DocumentStore().delete("orders", "o1")


def test_oplog_sequences_are_monotonic():
    store = DocumentStore()
    store.insert("orders", "o1", {"amount": 1})
    store.update("orders", "o1", {"amount": 2})
    store.delete("orders", "o1")
    seqs = [e["seq"] for e in store.oplog]
    assert seqs == [1, 2, 3]
    assert store.last_seq == 3


def test_oplog_timestamps_increase():
    store = DocumentStore()
    store.insert("orders", "o1", {"amount": 1})
    store.insert("orders", "o2", {"amount": 2})
    assert store.oplog[0]["ts"] < store.oplog[1]["ts"]


def test_oplog_entries_carry_valid_checksums():
    store = DocumentStore()
    store.insert("orders", "o1", {"amount": 1})
    store.update("orders", "o1", {"amount": 2})
    for entry in store.oplog:
        assert entry["checksum"] == entry_checksum(entry)


def test_snapshot_state_is_isolated_from_later_writes():
    store = DocumentStore()
    store.insert("orders", "o1", {"amount": 1})
    state = store.snapshot_state()
    store.update("orders", "o1", {"amount": 99})
    assert state["collections"]["orders"]["o1"]["amount"] == 1


def test_doc_count_spans_collections():
    store = DocumentStore()
    store.insert("orders", "o1", {"amount": 1})
    store.insert("customers", "c1", {"name": "A"})
    store.insert("customers", "c2", {"name": "B"})
    assert store.doc_count() == 3


def test_delete_entry_has_no_after_image():
    store = DocumentStore()
    store.insert("orders", "o1", {"amount": 1})
    entry = store.delete("orders", "o1")
    assert entry["op"] == "delete"
    assert entry["doc"] is None
