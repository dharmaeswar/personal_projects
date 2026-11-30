import copy

import pytest

from backup_engine.agent import BackupAgent, CorruptEntryError
from backup_engine.store import DocumentStore


def _seeded_store(n=250):
    store = DocumentStore()
    for i in range(n):
        store.insert("orders", f"o{i:04d}", {"amount": float(i), "status": "placed"})
    return store


def test_snapshot_covers_all_docs():
    store = _seeded_store(250)
    snap = BackupAgent().take_snapshot(store, chunk_size=100)
    assert snap.doc_count == 250
    assert snap.chunk_count == 3
    assert snap.last_seq == 250


def test_snapshot_chunks_are_checksummed_and_verify_clean():
    store = _seeded_store(10)
    agent = BackupAgent()
    snap = agent.take_snapshot(store, chunk_size=4)
    assert agent.verify_snapshot(snap) == []


def test_snapshot_of_empty_store_has_one_empty_chunk():
    snap = BackupAgent().take_snapshot(DocumentStore())
    assert snap.doc_count == 0
    assert snap.chunk_count == 1
    assert BackupAgent().verify_snapshot(snap) == []


def test_verify_snapshot_catches_tampered_chunk():
    store = _seeded_store(10)
    agent = BackupAgent()
    snap = agent.take_snapshot(store, chunk_size=5)
    tampered = copy.deepcopy(snap)
    tampered.chunks[0]["docs"][0]["doc"]["amount"] = -1
    problems = agent.verify_snapshot(tampered)
    assert any("checksum mismatch" in p for p in problems)


def test_verify_snapshot_catches_wrong_doc_count():
    store = _seeded_store(10)
    agent = BackupAgent()
    snap = agent.take_snapshot(store, chunk_size=5)
    snap.doc_count = 999
    problems = agent.verify_snapshot(snap)
    assert any("do not match doc_count" in p for p in problems)


def test_stream_oplog_after_snapshot_seq():
    store = _seeded_store(5)
    agent = BackupAgent()
    snap = agent.take_snapshot(store)
    store.insert("orders", "o-new", {"amount": 1})
    store.update("orders", "o0000", {"status": "shipped"})
    entries = list(agent.stream_oplog(store, snap.last_seq))
    assert [e["seq"] for e in entries] == [6, 7]
    assert entries[0]["op"] == "insert"
    assert entries[1]["op"] == "update"


def test_stream_oplog_empty_when_nothing_new():
    store = _seeded_store(5)
    agent = BackupAgent()
    snap = agent.take_snapshot(store)
    assert list(agent.stream_oplog(store, snap.last_seq)) == []


def test_stream_oplog_raises_on_corrupt_entry():
    store = _seeded_store(5)
    agent = BackupAgent()
    snap = agent.take_snapshot(store)
    store.insert("orders", "o-new", {"amount": 1})
    store.oplog[-1]["doc"]["amount"] = 12345  # tamper after checksum was computed
    with pytest.raises(CorruptEntryError):
        list(agent.stream_oplog(store, snap.last_seq))


def test_snapshot_ids_are_unique_per_agent():
    store = _seeded_store(3)
    agent = BackupAgent()
    snap1 = agent.take_snapshot(store)
    store.insert("orders", "o-new", {"amount": 1})
    snap2 = agent.take_snapshot(store)
    assert snap1.snapshot_id != snap2.snapshot_id
    assert snap2.created_ts > snap1.created_ts
