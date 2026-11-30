"""The backup agent: full snapshots plus incremental oplog streaming.

Mirrors the shape of the MongoDB Backup Atlas Core team: an agent that
captures a consistent snapshot of the data, chunks it with per-chunk
checksums, then streams the oplog so later restores can replay to any
point in time. Single-process and in-memory by design.
"""

import hashlib
import json
from dataclasses import dataclass, field

from .store import entry_checksum


class CorruptEntryError(ValueError):
    """Raised when a snapshot chunk or oplog entry fails its checksum."""


def _canonical(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


@dataclass
class Snapshot:
    snapshot_id: str
    created_ts: int
    last_seq: int
    chunks: list = field(default_factory=list)
    doc_count: int = 0

    @property
    def chunk_count(self):
        return len(self.chunks)


class BackupAgent:
    """Takes checksummed snapshots and streams the oplog after a snapshot."""

    def __init__(self, agent_id="backup-agent-1"):
        self.agent_id = agent_id
        self._snapshots_taken = 0

    def take_snapshot(self, store, chunk_size=100):
        """Capture the store state as checksummed chunks.

        Each chunk holds up to ``chunk_size`` documents plus a SHA-256 over
        its canonical JSON, so a damaged chunk is caught at restore time
        instead of silently restoring bad data.
        """
        self._snapshots_taken += 1
        state = store.snapshot_state()
        docs = []
        for collection in sorted(state["collections"]):
            for doc_id in sorted(state["collections"][collection]):
                docs.append({
                    "collection": collection,
                    "doc_id": doc_id,
                    "doc": state["collections"][collection][doc_id],
                })
        chunks = []
        for i in range(0, max(len(docs), 1), chunk_size):
            batch = docs[i:i + chunk_size]
            digest = hashlib.sha256(_canonical(batch)).hexdigest()
            chunks.append({"index": len(chunks), "docs": batch, "sha256": digest})
        return Snapshot(
            snapshot_id=f"snap-{state['clock']:06d}-{self._snapshots_taken}",
            created_ts=state["clock"],
            last_seq=state["last_seq"],
            chunks=chunks,
            doc_count=len(docs),
        )

    def stream_oplog(self, store, since_seq):
        """Yield oplog entries after ``since_seq``, verifying each checksum.

        Streaming stops loudly on the first corrupt entry instead of
        handing a restore code it cannot trust.
        """
        for entry in store.oplog:
            if entry["seq"] <= since_seq:
                continue
            if entry["checksum"] != entry_checksum(entry):
                raise CorruptEntryError(
                    f"oplog entry seq={entry['seq']} failed checksum verification"
                )
            yield entry

    def verify_snapshot(self, snapshot):
        """Recompute every chunk checksum; return a list of problems found."""
        problems = []
        if not snapshot.chunks:
            problems.append("snapshot has no chunks")
        seen_docs = 0
        for chunk in snapshot.chunks:
            digest = hashlib.sha256(_canonical(chunk["docs"])).hexdigest()
            if digest != chunk["sha256"]:
                problems.append(f"chunk {chunk['index']} checksum mismatch")
            seen_docs += len(chunk["docs"])
        if seen_docs != snapshot.doc_count:
            problems.append(
                f"chunk docs ({seen_docs}) do not match doc_count ({snapshot.doc_count})"
            )
        return problems
