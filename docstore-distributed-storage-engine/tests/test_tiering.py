from docstore.cluster import Cluster
from docstore.tiering import TierManager


def make_cluster():
    zones = {f"node-{i}": "zone-a" for i in range(5)}
    return Cluster(list(zones), replication_factor=3, zones=zones)


def test_sweep_moves_only_stale_documents_to_cold():
    cluster = make_cluster()
    cluster.put("old-doc", "stale")      # clock 1
    cluster.put("fresh-doc", "fresh")    # clock 2
    for i in range(10):
        cluster.put(f"filler-{i}", "x")  # clock 3..12
    cluster.get("fresh-doc")             # clock 13, refreshes fresh-doc
    tiering = TierManager(cold_after_ticks=5)
    moved = tiering.sweep(cluster)
    assert moved > 0
    for node_id in cluster.replica_set("old-doc"):
        assert cluster.nodes[node_id].store["old-doc"]["tier"] == "cold"
    for node_id in cluster.replica_set("fresh-doc"):
        assert cluster.nodes[node_id].store["fresh-doc"]["tier"] == "hot"


def test_compact_all_empties_wals():
    cluster = make_cluster()
    for i in range(10):
        cluster.put(f"doc-{i}", "v")
    tiering = TierManager()
    compacted = tiering.compact_all(cluster)
    assert compacted > 0
    for node in cluster.nodes.values():
        assert node.wal == []
    assert cluster.get("doc-0") == "v"  # data survives compaction


def test_tier_counts_add_up():
    cluster = make_cluster()
    cluster.put("a", "1")
    cluster.put("b", "2")
    tiering = TierManager()
    hot, cold = tiering.tier_counts(cluster)
    assert hot == 6  # 2 keys x RF 3, all hot
    assert cold == 0
