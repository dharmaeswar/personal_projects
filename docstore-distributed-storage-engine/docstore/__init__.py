"""Docstore distributed storage engine — a sharded, replicated document
store with quorum reads/writes, storage tiering, WAL compaction,
failure handling, and self-service provisioning.
"""

from .cluster import Cluster, QuorumUnavailableError
from .hashing import HashRing
from .node import NodeDownError, StorageNode
from .provisioning import Provisioner
from .resilience import check_health, failover_report, re_replicate
from .tiering import TierManager

__all__ = [
    "Cluster",
    "HashRing",
    "NodeDownError",
    "Provisioner",
    "QuorumUnavailableError",
    "StorageNode",
    "TierManager",
    "check_health",
    "failover_report",
    "re_replicate",
]
