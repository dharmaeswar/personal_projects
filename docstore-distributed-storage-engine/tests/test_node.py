import pytest

from docstore.node import NodeDownError, StorageNode


def test_put_get_roundtrip():
    node = StorageNode("n1", "zone-a")
    node.put("k1", "v1", 1, tick=1)
    assert node.get("k1", tick=2) == ("v1", 1)
    assert node.get("missing", tick=2) is None


def test_put_overwrites_with_newer_version():
    node = StorageNode("n1", "zone-a")
    node.put("k1", "v1", 1, tick=1)
    node.put("k1", "v2", 2, tick=2)
    assert node.get("k1", tick=3) == ("v2", 2)


def test_wal_grows_and_compact_clears_it():
    node = StorageNode("n1", "zone-a")
    node.put("k1", "v1", 1, tick=1)
    node.put("k2", "v2", 1, tick=2)
    assert len(node.wal) == 2
    assert node.compact() == 2
    assert node.wal == []
    assert node.get("k1", tick=3) == ("v1", 1)  # data survives compaction


def test_snapshot_is_a_copy():
    node = StorageNode("n1", "zone-a")
    node.put("k1", "v1", 1, tick=1)
    snap = node.snapshot()
    snap["k1"]["value"] = "tampered"
    assert node.get("k1", tick=2) == ("v1", 1)


def test_down_node_rejects_operations():
    node = StorageNode("n1", "zone-a")
    node.put("k1", "v1", 1, tick=1)
    node.fail()
    with pytest.raises(NodeDownError):
        node.put("k2", "v2", 1, tick=2)
    with pytest.raises(NodeDownError):
        node.get("k1", tick=2)
    node.recover()
    assert node.get("k1", tick=3) == ("v1", 1)


def test_replay_wal_applies_newer_versions_only():
    node = StorageNode("n1", "zone-a")
    node.put("k1", "v1", 1, tick=1)
    applied = node.replay_wal([
        {"seq": 9, "op": "put", "key": "k1", "value": "stale", "version": 1},
        {"seq": 10, "op": "put", "key": "k2", "value": "fresh", "version": 1},
    ])
    assert applied == 1
    assert node.get("k1", tick=2) == ("v1", 1)
    assert node.get("k2", tick=2) == ("fresh", 1)


def test_accounting_counts():
    node = StorageNode("n1", "zone-a")
    node.put("k1", "hello", 1, tick=1)
    node.put("k2", "world!", 1, tick=2)
    assert node.doc_count() == 2
    assert node.hot_count() == 2
    assert node.cold_count() == 0
    assert node.bytes_used() == len("hello") + len("world!")
