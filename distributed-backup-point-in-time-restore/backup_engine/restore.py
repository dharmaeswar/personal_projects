"""Point-in-time restore: snapshot plus oplog replay.

Restore picks the newest snapshot taken at or before the target time,
loads it, then replays the oplog entries after that snapshot's log
position up to the target timestamp. Every replayed entry is checksum
checked first, so a corrupt log can never produce a silently wrong
restore.
"""

import copy

from .agent import CorruptEntryError
from .store import DocumentStore, entry_checksum


class RestoreError(ValueError):
    """Raised when no snapshot covers the requested point in time."""


def _snapshot_state(snapshot):
    collections = {}
    for chunk in snapshot.chunks:
        for item in chunk["docs"]:
            collections.setdefault(item["collection"], {})[item["doc_id"]] = (
                copy.deepcopy(item["doc"])
            )
    return {
        "collections": collections,
        "last_seq": snapshot.last_seq,
        "clock": snapshot.created_ts,
    }


def _apply_entry(store, entry):
    if entry["op"] == "delete":
        store.collections.get(entry["collection"], {}).pop(entry["doc_id"], None)
    else:
        store.collections.setdefault(entry["collection"], {})[entry["doc_id"]] = (
            copy.deepcopy(entry["doc"])
        )


def restore_to_time(snapshots, oplog, target_ts):
    """Restore the data as it was at ``target_ts``.

    Returns ``(store, report)`` where the report names the snapshot used,
    how many oplog entries were replayed, and how many documents the
    restored store holds. Raises RestoreError when no snapshot exists at
    or before the target time, and CorruptEntryError on a bad checksum.
    """
    usable = [s for s in snapshots if s.created_ts <= target_ts]
    if not usable:
        raise RestoreError(
            f"no snapshot at or before ts={target_ts}; "
            "take a snapshot before restoring to this point in time"
        )
    snapshot = max(usable, key=lambda s: (s.created_ts, s.last_seq))
    store = DocumentStore()
    store.load_state(_snapshot_state(snapshot))
    replayed = 0
    for entry in sorted(oplog, key=lambda e: e["seq"]):
        if entry["seq"] <= snapshot.last_seq or entry["ts"] > target_ts:
            continue
        if entry["checksum"] != entry_checksum(entry):
            raise CorruptEntryError(
                f"oplog entry seq={entry['seq']} failed checksum verification"
            )
        _apply_entry(store, entry)
        replayed += 1
    store._clock = max(target_ts, store._clock)
    report = {
        "snapshot_id": snapshot.snapshot_id,
        "snapshot_ts": snapshot.created_ts,
        "target_ts": target_ts,
        "entries_replayed": replayed,
        "docs_restored": store.doc_count(),
    }
    return store, report
