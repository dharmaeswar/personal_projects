"""Storage efficiency: tiering and compaction.

Hot documents live in the memtable tier; documents untouched for
``cold_after_ticks`` logical ticks are migrated to the cold tier, the
model of automated storage tiering. Compaction folds each node's
write-ahead log into its snapshot and truncates the log, the model of
compaction tuning that keeps write amplification bounded.
"""


class TierManager:
    """Moves cold documents to the cold tier and compacts WALs."""

    def __init__(self, cold_after_ticks: int = 50):
        if cold_after_ticks < 1:
            raise ValueError("cold_after_ticks must be >= 1")
        self.cold_after_ticks = cold_after_ticks

    def sweep(self, cluster) -> int:
        """Migrate stale hot documents to the cold tier.

        Returns the number of documents moved.
        """
        moved = 0
        for node in cluster.nodes.values():
            if not node.up:
                continue
            for entry in node.store.values():
                if (
                    entry["tier"] == "hot"
                    and cluster.clock - entry["last_access"] >= self.cold_after_ticks
                ):
                    entry["tier"] = "cold"
                    moved += 1
        return moved

    def compact_all(self, cluster) -> int:
        """Compact every live node's WAL. Returns entries compacted."""
        total = 0
        for node in cluster.nodes.values():
            if node.up:
                total += node.compact()
        return total

    def tier_counts(self, cluster):
        """(hot, cold) document counts across live nodes."""
        hot = sum(n.hot_count() for n in cluster.nodes.values() if n.up)
        cold = sum(n.cold_count() for n in cluster.nodes.values() if n.up)
        return hot, cold
