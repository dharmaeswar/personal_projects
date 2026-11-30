"""Retention: keep the snapshots and log a restore window actually needs.

Snapshots are cheap to list and expensive to keep, so retention drops
everything but the newest ``keep`` snapshots. The oplog is then pruned to
the log position of the oldest kept snapshot: entries at or before that
position are already inside a snapshot and are never replayed again.
"""

from .agent import Snapshot


def prune_snapshots(snapshots, keep=3):
    """Return ``(kept, dropped)`` keeping the newest ``keep`` snapshots."""
    if keep < 1:
        raise ValueError("keep must be at least 1")
    ordered = sorted(snapshots, key=lambda s: (s.created_ts, s.last_seq))
    kept = ordered[-keep:]
    dropped = ordered[:-keep]
    return kept, dropped


def prune_oplog(oplog, keep_from_seq):
    """Drop oplog entries already covered by a snapshot.

    Entries with seq <= ``keep_from_seq`` are inside a snapshot, so only
    entries after that position are needed for point-in-time replay.
    Returns ``(kept, dropped_count)``.
    """
    kept = [e for e in oplog if e["seq"] > keep_from_seq]
    return kept, len(oplog) - len(kept)


def retention_plan(snapshots, oplog, keep=3):
    """One call that prunes snapshots and the oplog together.

    Returns ``(kept_snapshots, dropped_snapshots, kept_oplog, dropped_oplog)``.
    """
    kept_snaps, dropped_snaps = prune_snapshots(snapshots, keep=keep)
    oldest_seq = min(s.last_seq for s in kept_snaps) if kept_snaps else 0
    kept_oplog, dropped_oplog = prune_oplog(oplog, oldest_seq)
    return kept_snaps, dropped_snaps, kept_oplog, dropped_oplog
