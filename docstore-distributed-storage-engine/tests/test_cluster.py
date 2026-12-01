import pytest

from docstore.cluster import Cluster, QuorumUnavailableError


def make_cluster(nodes=5, rf=3):
    zones = {f"node-{i}": f"zone-{chr(ord('a') + i % 3)}" for i in range(nodes)}
    return Cluster(list(zones), replication_factor=rf, zones=zones)


def test_put_get_roundtrip_and_versions():
    cluster = make_cluster()
    assert cluster.put("doc-1", "alpha") == 1
    assert cluster.put("doc-1", "beta") == 2
    assert cluster.get("doc-1") == "beta"
    assert cluster.get("never-written") is None


def test_write_reaches_all_replicas():
    cluster = make_cluster()
    cluster.put("doc-1", "alpha")
    for node_id in cluster.replica_set("doc-1"):
        assert cluster.nodes[node_id].peek("doc-1") == ("alpha", 1)


def test_single_replica_failure_still_serves():
    cluster = make_cluster()
    cluster.put("doc-1", "alpha")
    cluster.fail_node(cluster.replica_set("doc-1")[0])
    assert cluster.get("doc-1") == "alpha"
    assert cluster.put("doc-1", "beta") == 2
    assert cluster.get("doc-1") == "beta"


def test_two_replica_failures_break_quorum():
    cluster = make_cluster()
    cluster.put("doc-1", "alpha")
    replicas = cluster.replica_set("doc-1")
    cluster.fail_node(replicas[0])
    cluster.fail_node(replicas[1])
    with pytest.raises(QuorumUnavailableError):
        cluster.get("doc-1")
    with pytest.raises(QuorumUnavailableError):
        cluster.put("doc-1", "gamma")


def test_read_repair_heals_stale_replica():
    cluster = make_cluster()
    cluster.put("doc-1", "v1")
    cluster.put("doc-1", "v2")
    stale_node = cluster.nodes[cluster.replica_set("doc-1")[2]]
    stale_node.put("doc-1", "v1", 1, tick=99)  # force a stale copy
    assert cluster.get("doc-1") == "v2"
    assert stale_node.peek("doc-1") == ("v2", 2)  # repaired by the read


def test_delete_is_a_tombstone():
    cluster = make_cluster()
    cluster.put("doc-1", "alpha")
    cluster.delete("doc-1")
    assert cluster.get("doc-1") is None
    # A later write after a delete still works and bumps the version.
    assert cluster.put("doc-1", "resurrected") == 3
    assert cluster.get("doc-1") == "resurrected"


def test_re_replicate_restores_factor_after_outage():
    cluster = make_cluster()
    for i in range(30):
        cluster.put(f"doc-{i}", f"value-{i}")
    victim = "node-1"
    cluster.fail_node(victim)
    # Node-1 held replicas, so at least one key is under-replicated now.
    assert any(cluster.live_replica_count(f"doc-{i}") < 3 for i in range(30))
    cluster.recover_node(victim)
    repaired = cluster.re_replicate()
    assert repaired >= 0
    for i in range(30):
        assert cluster.live_replica_count(f"doc-{i}") == 3
        assert cluster.get(f"doc-{i}") == f"value-{i}"


def test_add_node_keeps_data_readable():
    cluster = make_cluster()
    for i in range(40):
        cluster.put(f"doc-{i}", f"value-{i}")
    cluster.add_node("node-5", "zone-c")
    for i in range(40):
        assert cluster.get(f"doc-{i}") == f"value-{i}"
        assert cluster.live_replica_count(f"doc-{i}") == 3
    assert "node-5" in cluster.nodes


def test_remove_node_keeps_data_readable():
    cluster = make_cluster()
    for i in range(40):
        cluster.put(f"doc-{i}", f"value-{i}")
    cluster.remove_node("node-4")
    for i in range(40):
        assert cluster.get(f"doc-{i}") == f"value-{i}"
        assert cluster.live_replica_count(f"doc-{i}") == 3


def test_replication_factor_above_nodes_rejected():
    with pytest.raises(ValueError):
        Cluster(["n1", "n2"], replication_factor=3)
