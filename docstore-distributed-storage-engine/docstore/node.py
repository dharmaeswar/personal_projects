"""One storage node: a versioned document store with a write-ahead log.

Each document is stored with a monotonically increasing version, a
storage tier (``hot`` in the memtable, ``cold`` after tiering), and the
logical tick of its last access. Every write is appended to the WAL
before it lands in the store, so a node can rebuild its state by
replaying the log; compaction folds the WAL into a snapshot and
truncates it.
"""


class NodeDownError(Exception):
    """Raised when an operation targets a node that is down."""


class StorageNode:
    """A single replica node in the cluster."""

    def __init__(self, node_id: str, zone: str):
        self.node_id = node_id
        self.zone = zone
        self.up = True
        self.store = {}  # key -> {"value", "version", "tier", "last_access"}
        self.wal = []    # list of {"seq", "op", "key", "value", "version"}
        self.seq = 0

    # -- liveness ------------------------------------------------------
    def fail(self) -> None:
        self.up = False

    def recover(self) -> None:
        self.up = True

    def _check_up(self) -> None:
        if not self.up:
            raise NodeDownError(f"node {self.node_id} is down")

    # -- reads / writes -------------------------------------------------
    def put(self, key: str, value, version: int, tick: int) -> int:
        """Apply a versioned write. Returns the WAL sequence number."""
        self._check_up()
        self.seq += 1
        self.wal.append(
            {"seq": self.seq, "op": "put", "key": key,
             "value": value, "version": version}
        )
        self.store[key] = {
            "value": value,
            "version": version,
            "tier": "hot",
            "last_access": tick,
        }
        return self.seq

    def get(self, key: str, tick: int):
        """Return (value, version) or None; refreshes last-access tick."""
        self._check_up()
        entry = self.store.get(key)
        if entry is None:
            return None
        entry["last_access"] = tick
        return entry["value"], entry["version"]

    def peek(self, key: str):
        """Read without touching last-access (used by repair / checks)."""
        self._check_up()
        entry = self.store.get(key)
        if entry is None:
            return None
        return entry["value"], entry["version"]

    def delete_key(self, key: str) -> bool:
        """Drop a key from this node's store (rebalance cleanup)."""
        self._check_up()
        return self.store.pop(key, None) is not None

    def has_key(self, key: str) -> bool:
        self._check_up()
        return key in self.store

    # -- durability -----------------------------------------------------
    def snapshot(self):
        """A deep copy of the store (what a snapshot backup would hold)."""
        self._check_up()
        return {k: dict(v) for k, v in self.store.items()}

    def replay_wal(self, entries) -> int:
        """Re-apply WAL entries onto this node; returns entries applied."""
        self._check_up()
        applied = 0
        for entry in entries:
            if entry["op"] == "put":
                current = self.store.get(entry["key"])
                if current is None or entry["version"] > current["version"]:
                    self.store[entry["key"]] = {
                        "value": entry["value"],
                        "version": entry["version"],
                        "tier": "hot",
                        "last_access": current["last_access"]
                        if current else 0,
                    }
                    applied += 1
        return applied

    def compact(self) -> int:
        """Fold the WAL into the snapshot and truncate it.

        Returns the number of WAL entries compacted away.
        """
        self._check_up()
        compacted = len(self.wal)
        self.wal = []
        return compacted

    # -- accounting -----------------------------------------------------
    def doc_count(self) -> int:
        return len(self.store)

    def hot_count(self) -> int:
        return sum(1 for e in self.store.values() if e["tier"] == "hot")

    def cold_count(self) -> int:
        return sum(1 for e in self.store.values() if e["tier"] == "cold")

    def bytes_used(self) -> int:
        total = 0
        for entry in self.store.values():
            if entry["value"] is not None:
                total += len(str(entry["value"]).encode("utf-8"))
        return total
