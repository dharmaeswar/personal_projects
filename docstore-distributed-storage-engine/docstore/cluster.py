"""The cluster: sharded, replicated document storage with quorum I/O.

Placement comes from the consistent-hash ring: every key lives on
``replication_factor`` distinct nodes. Writes need a quorum of replica
acks (``RF // 2 + 1``); reads need a quorum of replica answers and pick
the highest version, then read-repair any stale replica. A failed node
keeps the cluster available as long as a quorum of each key's replicas
stays up; re-replication restores the target factor afterwards.
"""

from .hashing import HashRing
from .node import NodeDownError, StorageNode


class QuorumUnavailableError(Exception):
    """Too few replicas are up to meet quorum for a key."""


class Cluster:
    """A sharded, replicated document-store cluster."""

    def __init__(self, node_ids, replication_factor: int = 3, zones=None):
        if replication_factor < 1:
            raise ValueError("replication_factor must be >= 1")
        if replication_factor > len(node_ids):
            raise ValueError("replication_factor exceeds node count")
        zones = zones or {}
        self.nodes = {
            node_id: StorageNode(node_id, zones.get(node_id, "zone-a"))
            for node_id in node_ids
        }
        self.ring = HashRing(list(node_ids))
        self.replication_factor = replication_factor
        self.clock = 0          # logical tick, advanced on every write
        self.versions = {}      # key -> latest version number

    # -- quorum ---------------------------------------------------------
    @property
    def quorum(self) -> int:
        return self.replication_factor // 2 + 1

    def replica_set(self, key: str):
        return self.ring.replicas_for(key, self.replication_factor)

    # -- writes / reads --------------------------------------------------
    def put(self, key: str, value) -> int:
        """Quorum write. Returns the new version number."""
        self.clock += 1
        version = self.versions.get(key, 0) + 1
        acks = 0
        for node_id in self.replica_set(key):
            node = self.nodes[node_id]
            try:
                node.put(key, value, version, self.clock)
                acks += 1
            except NodeDownError:
                continue
        if acks >= 1:
            # A replica stored this version, so record it even if the
            # write missed quorum — the next write must use a higher one.
            self.versions[key] = version
        if acks < self.quorum:
            raise QuorumUnavailableError(
                f"write for {key!r}: only {acks} of {self.quorum} quorum acks"
            )
        return version

    def get(self, key: str):
        """Quorum read with read repair. Returns the value or None."""
        self.clock += 1
        answers = []
        live_replicas = []
        for node_id in self.replica_set(key):
            node = self.nodes[node_id]
            try:
                result = node.get(key, self.clock)
                live_replicas.append(node_id)
                if result is not None:
                    answers.append(result)
            except NodeDownError:
                continue
        if len(live_replicas) < self.quorum:
            raise QuorumUnavailableError(
                f"read for {key!r}: only {len(live_replicas)} live replicas"
            )
        if not answers:
            return None
        value, version = max(answers, key=lambda item: item[1])
        if value is None:
            return None
        # Read repair: bring stale or missing live replicas up to date.
        for node_id in live_replicas:
            node = self.nodes[node_id]
            current = node.peek(key)
            if current is None or current[1] < version:
                node.put(key, value, version, self.clock)
        return value

    def delete(self, key: str) -> int:
        """Versioned tombstone write (a delete is a write of None)."""
        return self.put(key, None)

    # -- membership ------------------------------------------------------
    def fail_node(self, node_id: str) -> None:
        self.nodes[node_id].fail()

    def recover_node(self, node_id: str) -> None:
        self.nodes[node_id].recover()

    def add_node(self, node_id: str, zone: str = "zone-a") -> None:
        if node_id in self.nodes:
            raise ValueError(f"node {node_id} already exists")
        if self.replication_factor > len(self.nodes) + 1:
            raise ValueError("replication_factor exceeds node count")
        self.nodes[node_id] = StorageNode(node_id, zone)
        self.ring.add_node(node_id)
        return self.rebalance()

    def remove_node(self, node_id: str) -> None:
        if node_id not in self.nodes:
            raise ValueError(f"unknown node {node_id}")
        if len(self.nodes) - 1 < self.replication_factor:
            raise ValueError("removing this node would break replication")
        self.nodes[node_id].fail()
        self.ring.remove_node(node_id)
        del self.nodes[node_id]
        return self.rebalance()

    # -- repair / rebalance ----------------------------------------------
    def all_keys(self):
        keys = set(self.versions)
        for node in self.nodes.values():
            if node.up:
                keys.update(node.store.keys())
        return sorted(keys)

    def live_replica_count(self, key: str) -> int:
        count = 0
        for node_id in self.replica_set(key):
            node = self.nodes[node_id]
            if node.up and node.has_key(key):
                count += 1
        return count

    def latest_version(self, key: str):
        """Highest (value, version) for a key across live replicas."""
        best = None
        for node_id in self.replica_set(key):
            node = self.nodes[node_id]
            if not node.up:
                continue
            result = node.peek(key)
            if result is not None and (best is None or result[1] > best[1]):
                best = result
        if best is None:
            version = self.versions.get(key)
            if version is None:
                return None
            return None, version
        return best

    def re_replicate(self) -> int:
        """Restore the target replica count for every under-replicated key.

        Returns the number of keys repaired.
        """
        repaired = 0
        for key in self.all_keys():
            latest = self.latest_version(key)
            if latest is None:
                continue
            value, version = latest
            desired = self.replica_set(key)
            missing = [
                node_id for node_id in desired
                if self.nodes[node_id].up
                and not self.nodes[node_id].has_key(key)
            ]
            if not missing:
                continue
            for node_id in missing:
                self.nodes[node_id].put(key, value, version, self.clock)
            repaired += 1
        return repaired

    def rebalance(self) -> int:
        """Move keys to their current replica sets after membership change.

        Copies the latest version onto nodes that newly own a key and
        removes it from live nodes that no longer own it. Returns the
        number of keys moved.
        """
        moved = 0
        for key in self.all_keys():
            latest = self.latest_version(key)
            if latest is None:
                continue
            value, version = latest
            desired = set(self.replica_set(key))
            # Only clean up stale copies once a live desired replica holds
            # the latest version — otherwise a membership change during an
            # outage could delete the only surviving copy of the key.
            anchored = any(
                self.nodes[n].up
                and (cur := self.nodes[n].peek(key)) is not None
                and cur[1] >= version
                for n in desired
            )
            for node_id, node in self.nodes.items():
                if not node.up:
                    continue
                if node_id in desired:
                    current = node.peek(key)
                    if current is None or current[1] < version:
                        node.put(key, value, version, self.clock)
                        moved += 1
                elif anchored:
                    if node.has_key(key):
                        node.delete_key(key)
                        moved += 1
        return moved
