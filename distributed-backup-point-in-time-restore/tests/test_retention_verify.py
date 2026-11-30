import copy

import pytest

from backup_engine.agent import BackupAgent
from backup_engine.retention import prune_oplog, prune_snapshots, retention_plan
from backup_engine.store import DocumentStore
from backup_engine.verify import verify_backup, verify_oplog, verify_snapshot


def _three_snapshots():
    agent = BackupAgent()
    store = DocumentStore()
    snaps = []
    for batch in range(3):
        store.insert("orders", f"o{batch}", {"amount": batch})
        snaps.append(agent.take_snapshot(store))
    return store, snaps


def test_prune_snapshots_keeps_newest_n():
    _, snaps = _three_snapshots()
    kept, dropped = prune_snapshots(snaps, keep=2)
    assert len(kept) == 2
    assert len(dropped) == 1
    assert dropped[0].snapshot_id == snaps[0].snapshot_id
    assert kept[-1].snapshot_id == snaps[-1].snapshot_id


def test_prune_snapshots_keep_all_when_fewer_exist():
    _, snaps = _three_snapshots()
    kept, dropped = prune_snapshots(snaps, keep=5)
    assert len(kept) == 3
    assert dropped == []


def test_prune_snapshots_keep_zero_raises():
    _, snaps = _three_snapshots()
    with pytest.raises(ValueError):
        prune_snapshots(snaps, keep=0)


def test_prune_oplog_drops_entries_covered_by_snapshot():
    store, snaps = _three_snapshots()
    kept, dropped = prune_oplog(store.oplog, snaps[0].last_seq)
    assert dropped == 1
    assert all(e["seq"] > snaps[0].last_seq for e in kept)


def test_retention_plan_prunes_both_together():
    store, snaps = _three_snapshots()
    kept_snaps, dropped_snaps, kept_oplog, dropped_oplog = retention_plan(
        snaps, store.oplog, keep=2
    )
    assert len(kept_snaps) == 2
    assert len(dropped_snaps) == 1
    # Oldest kept snapshot covers seq 2, so only the seq-3 entry survives.
    assert [e["seq"] for e in kept_oplog] == [3]
    assert dropped_oplog == 2


def test_verify_snapshot_clean():
    store, snaps = _three_snapshots()
    assert verify_snapshot(snaps[0]) == []


def test_verify_snapshot_empty_chunks_flagged():
    store, snaps = _three_snapshots()
    broken = copy.deepcopy(snaps[0])
    broken.chunks = []
    assert any("no chunks" in p for p in verify_snapshot(broken))


def test_verify_oplog_clean():
    store, _ = _three_snapshots()
    assert verify_oplog(store.oplog) == []


def test_verify_oplog_detects_sequence_gap():
    store, _ = _three_snapshots()
    gapped = [e for e in store.oplog if e["seq"] != 2]
    problems = verify_oplog(gapped)
    assert any("sequence gap" in p for p in problems)


def test_verify_oplog_detects_bad_checksum():
    store, _ = _three_snapshots()
    tampered = copy.deepcopy(store.oplog)
    tampered[1]["doc"]["amount"] = 999
    problems = verify_oplog(tampered)
    assert any("checksum mismatch" in p for p in problems)


def test_verify_oplog_detects_backwards_timestamp():
    store, _ = _three_snapshots()
    shuffled = copy.deepcopy(store.oplog)
    shuffled[1]["ts"] = shuffled[0]["ts"] - 5
    problems = verify_oplog(shuffled)
    assert any("goes backwards" in p for p in problems)


def test_verify_backup_combines_snapshot_and_oplog():
    agent = BackupAgent()
    store = DocumentStore()
    store.insert("orders", "o1", {"amount": 10})
    snap = agent.take_snapshot(store)
    store.insert("orders", "o2", {"amount": 20})
    assert verify_backup(snap, store.oplog) == []
    store.oplog[-1]["doc"]["amount"] = 999
    assert verify_backup(snap, store.oplog) != []
