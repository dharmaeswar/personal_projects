"""Tests for the desktop sync client (virtual file system, journal, offline queue)."""

import pytest

from backup_engine.sync_client import (
    ChangeJournal,
    LocalEventBus,
    SyncClient,
    SyncError,
    TransientRemoteError,
    VirtualFileTree,
    chunk_checksums,
    content_hash,
    run_sync_demo,
    seed_sync_client,
)


def _client(n=10):
    return seed_sync_client(n)


def test_placeholder_tree_counts_and_sizes():
    client = _client(50)
    assert client.tree.count() == 50
    assert client.tree.hydrated_count() == 0
    assert client.tree.total_size() == sum(len(f"seeded report {i}\n") for i in range(50))


def test_hydrate_verifies_hash_and_evict_returns_to_placeholder():
    client = _client(5)
    path = "Documents/report-0001.txt"
    entry = client.tree.get(path)
    assert not entry.hydrated
    client.tree.hydrate(path, b"seeded report 1\n")
    assert entry.hydrated and entry.content == b"seeded report 1\n"
    client.tree.evict(path)
    assert not entry.hydrated and entry.content is None
    assert client.tree.get(path).content_hash == entry.content_hash


def test_hydrate_rejects_wrong_content():
    client = _client(5)
    with pytest.raises(SyncError):
        client.tree.hydrate("Documents/report-0001.txt", b"tampered content\n")


def test_duplicate_placeholder_and_unknown_path_raise():
    tree = VirtualFileTree()
    tree.add_placeholder("a.txt", 3, content_hash(b"abc"))
    with pytest.raises(SyncError):
        tree.add_placeholder("a.txt", 3, content_hash(b"abc"))
    with pytest.raises(SyncError):
        tree.get("missing.txt")
    with pytest.raises(SyncError):
        tree.remove("missing.txt")


def test_journal_orders_changes_and_rejects_bad_ops():
    journal = ChangeJournal()
    journal.record("create", "a.txt")
    journal.record("update", "a.txt")
    journal.record("delete", "b.txt")
    assert [e["seq"] for e in journal.entries] == [1, 2, 3]
    assert [e["path"] for e in journal.since(1)] == ["a.txt", "b.txt"]
    with pytest.raises(SyncError):
        journal.record("explode", "a.txt")


def test_chunk_checksums_cover_content():
    data = b"x" * 9000
    sums = chunk_checksums(data, chunk_size=4096)
    assert len(sums) == 3
    assert sums[0] == sums[1] != sums[2]
    assert chunk_checksums(b"") == [content_hash(b"")]


def test_local_create_uploads_with_checksummed_chunks():
    client = _client(5)
    client.apply_local_change("create", "Documents/notes.txt", b"hello sync\n")
    report = client.sync()
    assert report["uploaded"] == 1
    remote = client.remote["Documents/notes.txt"]
    assert remote["content_hash"] == content_hash(b"hello sync\n")
    assert remote["chunks"] == chunk_checksums(b"hello sync\n")
    assert remote["version"] == 1


def test_local_update_bumps_remote_version():
    client = _client(5)
    path = "Documents/report-0002.txt"
    client.apply_local_change("update", path, b"v2 content\n")
    report = client.sync()
    assert report["uploaded"] == 1
    assert client.remote[path]["version"] == 2
    assert client.remote[path]["content_hash"] == content_hash(b"v2 content\n")


def test_local_delete_removes_remote():
    client = _client(5)
    path = "Documents/report-0003.txt"
    client.apply_local_change("delete", path)
    report = client.sync()
    assert report["deleted_remote"] == 1
    assert path not in client.remote
    assert path not in client.tree.entries


def test_rename_moves_remote_entry():
    client = _client(5)
    client.apply_local_change("rename", "Documents/report-0000.txt",
                              new_path="Documents/report-renamed.txt")
    report = client.sync()
    assert "Documents/report-0000.txt" not in client.remote
    assert "Documents/report-renamed.txt" in client.remote
    assert report["uploaded"] == 1


def test_remote_new_file_downloads_as_placeholder():
    client = _client(5)
    data = b"shared by a teammate\n"
    client.remote["Documents/shared.txt"] = {
        "content_hash": content_hash(data), "size": len(data),
        "version": 1, "chunks": chunk_checksums(data),
    }
    report = client.sync()
    assert report["downloaded"] == 1
    entry = client.tree.get("Documents/shared.txt")
    assert not entry.hydrated  # placeholder until opened
    client.tree.hydrate("Documents/shared.txt", data)
    assert entry.hydrated


def test_remote_only_edit_downloads():
    client = _client(5)
    path = "Documents/report-0004.txt"
    data = b"teammate rewrote this\n"
    client.remote[path] = {"content_hash": content_hash(data), "size": len(data),
                           "version": 2, "chunks": chunk_checksums(data)}
    report = client.sync()
    assert report["downloaded"] == 1
    assert client.tree.get(path).content_hash == content_hash(data)


def test_conflict_keeps_both_copies():
    client = _client(5)
    path = "Documents/report-0001.txt"
    client.apply_local_change("update", path, b"my local edit\n")
    data = b"teammate edit\n"
    client.remote[path] = {"content_hash": content_hash(data), "size": len(data),
                           "version": 2, "chunks": chunk_checksums(data)}
    report = client.sync()
    assert len(report["conflicts"]) == 1
    kept = report["conflicts"][0]["kept_as"]
    assert kept == "Documents/report-0001 (conflict 1).txt"
    assert client.tree.get(kept).content == b"my local edit\n"
    assert client.tree.get(path).content_hash == content_hash(data)
    assert report["downloaded"] == 1


def test_offline_queues_and_flushes_on_reconnect():
    client = _client(5)
    client.set_online(False)
    client.apply_local_change("create", "Documents/offline.txt", b"written offline\n")
    offline = client.sync()
    assert offline["queued"] == 1
    assert offline["uploaded"] == 0
    assert "Documents/offline.txt" not in client.remote
    client.set_online(True)
    report = client.sync()
    assert report["uploaded"] == 1
    assert "Documents/offline.txt" in client.remote


def test_transient_failure_retries_with_recorded_backoff():
    client = _client(5)
    client.fail_next_uploads = 2
    client.apply_local_change("create", "Documents/retry.txt", b"retry me\n")
    report = client.sync()
    assert report["uploaded"] == 1
    assert report["retries"] == 2
    assert client.retry_delays == [1, 2]
    assert "Documents/retry.txt" in client.remote


def test_persistent_failure_is_reported_not_raised():
    client = _client(5)
    client.fail_next_uploads = 99
    client.apply_local_change("create", "Documents/doomed.txt", b"never lands\n")
    report = client.sync()
    assert report["uploaded"] == 0
    assert len(report["errors"]) == 1
    assert "Documents/doomed.txt" not in client.remote


def test_event_bus_fifo_and_unknown_kind():
    bus = LocalEventBus()
    bus.send("ui", "file-changed", {"path": "a.txt"})
    bus.send("engine", "sync-finished", {"uploaded": 1})
    assert bus.pending() == 2
    first = bus.receive()
    assert first["kind"] == "file-changed" and first["sender"] == "ui"
    assert len(bus.drain()) == 1
    assert bus.receive() is None
    with pytest.raises(SyncError):
        bus.send("ui", "teleport", {})


def test_sync_emits_bus_messages():
    client = _client(5)
    client.apply_local_change("create", "Documents/bus.txt", b"bus test\n")
    client.sync()
    kinds = [m["kind"] for m in client.bus.drain()]
    assert "file-changed" in kinds
    assert "sync-started" in kinds
    assert "sync-finished" in kinds


def test_large_placeholder_tree_syncs_fast():
    client = seed_sync_client(5000)
    assert client.tree.count() == 5000
    report = client.sync()
    assert report["uploaded"] == 0
    assert report["downloaded"] == 0
    assert client.tree.hydrated_count() == 0


def test_run_sync_demo_end_to_end():
    demo = run_sync_demo(200)
    assert demo["files_in_tree"] == 202  # 200 seeded + new note + conflict copy
    assert demo["offline_queued"] == 2  # the local edit + the offline note
    assert demo["uploaded_chunks"] == 1  # the offline note
    assert demo["downloaded"] == 1  # the conflicted file, server version wins the path
    assert len(demo["conflicts"]) == 1
    assert demo["retries"] == 0


def test_apply_change_without_content_raises():
    client = _client(5)
    with pytest.raises(SyncError):
        client.apply_local_change("create", "Documents/empty.txt")
    with pytest.raises(SyncError):
        client.apply_local_change("rename", "Documents/report-0000.txt")
    with pytest.raises(SyncError):
        client.apply_local_change("explode", "Documents/report-0000.txt")
