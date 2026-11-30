"""Distributed backup and point-in-time restore engine (demo implementation)."""

from .agent import BackupAgent, CorruptEntryError, Snapshot
from .restore import RestoreError, restore_to_time
from .retention import prune_oplog, prune_snapshots, retention_plan
from .store import DocumentStore, StoreError
from .verify import verify_backup, verify_oplog, verify_snapshot

__all__ = [
    "BackupAgent",
    "CorruptEntryError",
    "Snapshot",
    "DocumentStore",
    "StoreError",
    "RestoreError",
    "restore_to_time",
    "prune_oplog",
    "prune_snapshots",
    "retention_plan",
    "verify_backup",
    "verify_oplog",
    "verify_snapshot",
]
