"""Consistent-hash ring for shard placement.

Keys are mapped to replica sets by walking clockwise around a ring of
virtual nodes, the same placement idea used by Dynamo-style document
stores: a key's replicas are the first N distinct physical nodes met
clockwise from the key's hash. Adding or removing a node only moves the
keys whose clockwise neighbourhood changes.
"""

import hashlib


def _hash(value: str) -> int:
    return int(hashlib.sha256(value.encode("utf-8")).hexdigest(), 16)


class HashRing:
    """A consistent-hash ring with virtual nodes."""

    def __init__(self, node_ids, virtual_nodes: int = 100):
        if not node_ids:
            raise ValueError("ring needs at least one node")
        if virtual_nodes < 1:
            raise ValueError("virtual_nodes must be >= 1")
        self.virtual_nodes = virtual_nodes
        self._ring = []  # sorted list of (hash, node_id)
        for node_id in node_ids:
            self.add_node(node_id)

    def add_node(self, node_id: str) -> None:
        for i in range(self.virtual_nodes):
            point = _hash(f"{node_id}#{i}")
            self._ring.append((point, node_id))
        self._ring.sort(key=lambda item: item[0])

    def remove_node(self, node_id: str) -> None:
        self._ring = [item for item in self._ring if item[1] != node_id]
        if not self._ring:
            raise ValueError("cannot remove the last node from the ring")

    def nodes(self):
        """Physical node ids currently on the ring, in first-seen order."""
        seen = []
        for _, node_id in self._ring:
            if node_id not in seen:
                seen.append(node_id)
        return seen

    def replicas_for(self, key: str, count: int):
        """First `count` distinct nodes clockwise from the key's hash."""
        if count < 1:
            raise ValueError("count must be >= 1")
        if count > len(self.nodes()):
            raise ValueError("count exceeds the number of nodes on the ring")
        key_hash = _hash(key)
        # Binary search for the first ring point at or after the key hash.
        lo, hi = 0, len(self._ring)
        while lo < hi:
            mid = (lo + hi) // 2
            if self._ring[mid][0] < key_hash:
                lo = mid + 1
            else:
                hi = mid
        start = lo % len(self._ring)
        replicas = []
        idx = start
        while len(replicas) < count:
            node_id = self._ring[idx % len(self._ring)][1]
            if node_id not in replicas:
                replicas.append(node_id)
            idx += 1
        return replicas

    def owner_for(self, key: str) -> str:
        """Primary (first) replica for a key."""
        return self.replicas_for(key, 1)[0]
