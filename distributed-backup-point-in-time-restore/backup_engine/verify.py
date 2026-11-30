"""Integrity verification for snapshots and the oplog.

Verification is the step that runs before a restore is trusted: chunk
checksums, document counts, oplog sequence continuity, entry checksums,
and timestamp monotonicity. It reports problems as plain strings instead
of raising, so a scheduled check can list everything wrong at once.
"""

from .store import entry_checksum


def verify_snapshot(snapshot):
    """Check one snapshot's chunks and counts; return a list of problems."""
    problems = []
    if not snapshot.chunks:
        problems.append("snapshot has no chunks")
    seen_docs = 0
    for chunk in snapshot.chunks:
        import hashlib
        import json

        digest = hashlib.sha256(
            json.dumps(chunk["docs"], sort_keys=True, separators=(",", ":")).encode(
                "utf-8"
            )
        ).hexdigest()
        if digest != chunk["sha256"]:
            problems.append(f"chunk {chunk['index']} checksum mismatch")
        seen_docs += len(chunk["docs"])
    if seen_docs != snapshot.doc_count:
        problems.append(
            f"chunk docs ({seen_docs}) do not match doc_count ({snapshot.doc_count})"
        )
    return problems


def verify_oplog(oplog):
    """Check sequence continuity, checksums, and timestamps; return problems."""
    problems = []
    prev_seq = None
    prev_ts = None
    for entry in sorted(oplog, key=lambda e: e["seq"]):
        if prev_seq is not None and entry["seq"] != prev_seq + 1:
            problems.append(
                f"sequence gap: seq jumps from {prev_seq} to {entry['seq']}"
            )
        if entry["checksum"] != entry_checksum(entry):
            problems.append(f"seq {entry['seq']} checksum mismatch")
        if prev_ts is not None and entry["ts"] < prev_ts:
            problems.append(
                f"seq {entry['seq']} timestamp goes backwards ({entry['ts']} < {prev_ts})"
            )
        prev_seq = entry["seq"]
        prev_ts = entry["ts"]
    return problems


def verify_backup(snapshot, oplog):
    """Verify a snapshot and the oplog entries after it; return problems."""
    problems = verify_snapshot(snapshot)
    tail = [e for e in oplog if e["seq"] > snapshot.last_seq]
    problems.extend(verify_oplog(tail))
    return problems
