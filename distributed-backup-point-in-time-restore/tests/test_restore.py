import copy

import pytest

from backup_engine.agent import BackupAgent, CorruptEntryError
from backup_engine.restore import RestoreError, restore_to_time
from backup_engine.store import DocumentStore


def _store_with_history():
    """Snapshot at t1, two updates, snapshot at t2, one delete after t2."""
    agent = BackupAgent()
    store = DocumentStore()
    store.insert("orders", "o1", {"amount": 10, "status": "placed"})
    store.insert("orders", "o2", {"amount": 20, "status": "placed"})
    snap1 = agent.take_snapshot(store)
    store.update("orders", "o1", {"amount": 11})
    t_mid = store.clock
    store.update("orders", "o2", {"status": "shipped"})
    snap2 = agent.take_snapshot(store)
    store.delete("orders", "o1")
    return store, agent, snap1, snap2, t_mid


def test_restore_to_exact_snapshot_time():
    store, _, snap1, _, _ = _store_with_history()
    restored, report = restore_to_time([snap1], store.oplog, snap1.created_ts)
    assert restored.get("orders", "o1")["amount"] == 10
    assert report["entries_replayed"] == 0


def test_restore_replays_updates_between_snapshot_and_target():
    store, _, snap1, _, t_mid = _store_with_history()
    restored, report = restore_to_time([snap1], store.oplog, t_mid)
    assert restored.get("orders", "o1")["amount"] == 11
    assert restored.get("orders", "o2")["status"] == "placed"
    assert report["entries_replayed"] == 1


def test_restore_picks_newest_snapshot_before_target():
    store, _, snap1, snap2, t_mid = _store_with_history()
    restored, report = restore_to_time([snap1, snap2], store.oplog, snap2.created_ts)
    assert report["snapshot_id"] == snap2.snapshot_id
    assert restored.get("orders", "o2")["status"] == "shipped"
    assert report["entries_replayed"] == 0


def test_restore_does_not_include_writes_after_target():
    store, _, snap1, snap2, _ = _store_with_history()
    restored, _ = restore_to_time([snap1, snap2], store.oplog, snap2.created_ts)
    assert restored.get("orders", "o1") is not None  # delete happened after target


def test_restore_before_first_snapshot_raises():
    store, _, snap1, _, _ = _store_with_history()
    with pytest.raises(RestoreError):
        restore_to_time([snap1], store.oplog, snap1.created_ts - 1)


def test_restore_with_no_snapshots_raises():
    store, _, _, _, _ = _store_with_history()
    with pytest.raises(RestoreError):
        restore_to_time([], store.oplog, store.clock)


def test_restore_replays_delete_within_window():
    agent = BackupAgent()
    store = DocumentStore()
    store.insert("orders", "o1", {"amount": 10})
    snap = agent.take_snapshot(store)
    store.delete("orders", "o1")
    target = store.clock
    restored, report = restore_to_time([snap], store.oplog, target)
    assert restored.get("orders", "o1") is None
    assert report["entries_replayed"] == 1


def test_restore_replays_later_insert_within_window():
    agent = BackupAgent()
    store = DocumentStore()
    store.insert("orders", "o1", {"amount": 10})
    snap = agent.take_snapshot(store)
    store.insert("orders", "o2", {"amount": 20})
    target = store.clock
    restored, report = restore_to_time([snap], store.oplog, target)
    assert restored.get("orders", "o2")["amount"] == 20
    assert report["docs_restored"] == 2


def test_restore_raises_on_corrupt_oplog_entry():
    agent = BackupAgent()
    store = DocumentStore()
    store.insert("orders", "o1", {"amount": 10})
    snap = agent.take_snapshot(store)
    store.update("orders", "o1", {"amount": 11})
    store.oplog[-1]["doc"]["amount"] = 999  # tamper after checksum was computed
    with pytest.raises(CorruptEntryError):
        restore_to_time([snap], store.oplog, store.clock)


def test_restore_does_not_mutate_source_store():
    store, _, snap1, _, t_mid = _store_with_history()
    before = copy.deepcopy(store.collections)
    restore_to_time([snap1], store.oplog, t_mid)
    assert store.collections == before
