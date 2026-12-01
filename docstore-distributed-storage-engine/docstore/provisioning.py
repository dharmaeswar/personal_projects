"""Self-service provisioning: collections, scale-out, capacity reports.

This is the agentified developer workflow from the role: a developer
provisions a collection, scales the cluster out (or back), and reads a
capacity report — without filing a ticket against the storage team.
"""


class Provisioner:
    """Self-service provisioning on top of a Cluster."""

    def __init__(self, cluster):
        self.cluster = cluster
        self.collections = {}  # name -> {"replication_factor", "keys"}

    def create_collection(self, name: str, replication_factor: int = None):
        """Register a collection. Returns its record."""
        if name in self.collections:
            raise ValueError(f"collection {name!r} already exists")
        rf = replication_factor or self.cluster.replication_factor
        if rf > len(self.cluster.nodes):
            raise ValueError("replication_factor exceeds node count")
        record = {"name": name, "replication_factor": rf, "keys": 0}
        self.collections[name] = record
        return record

    def put(self, collection: str, key: str, value) -> int:
        """Write into a collection (namespaced key). Returns version."""
        if collection not in self.collections:
            raise ValueError(f"unknown collection {collection!r}")
        version = self.cluster.put(f"{collection}:{key}", value)
        self.collections[collection]["keys"] += 1
        return version

    def get(self, collection: str, key: str):
        if collection not in self.collections:
            raise ValueError(f"unknown collection {collection!r}")
        return self.cluster.get(f"{collection}:{key}")

    def add_node(self, node_id: str, zone: str = "zone-a"):
        """Scale out: add a node and rebalance. Returns keys moved."""
        moved = self.cluster.add_node(node_id, zone)
        return {"node": node_id, "zone": zone, "keys_moved": moved}

    def remove_node(self, node_id: str):
        """Scale back: remove a node and rebalance. Returns keys moved."""
        moved = self.cluster.remove_node(node_id)
        return {"node": node_id, "keys_moved": moved}

    def capacity_report(self):
        """Per-node and total capacity: docs, hot/cold split, bytes."""
        per_node = {}
        total_docs = total_bytes = 0
        for node_id, node in self.cluster.nodes.items():
            entry = {
                "up": node.up,
                "zone": node.zone,
                "docs": node.doc_count(),
                "hot": node.hot_count(),
                "cold": node.cold_count(),
                "bytes": node.bytes_used(),
                "wal_entries": len(node.wal),
            }
            per_node[node_id] = entry
            total_docs += entry["docs"]
            total_bytes += entry["bytes"]
        return {
            "nodes": per_node,
            "total_nodes": len(self.cluster.nodes),
            "live_nodes": sum(1 for n in self.cluster.nodes.values() if n.up),
            "total_docs": total_docs,
            "total_bytes": total_bytes,
            "replication_factor": self.cluster.replication_factor,
            "collections": sorted(self.collections),
        }
