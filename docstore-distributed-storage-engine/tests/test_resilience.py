from docstore.cluster import Cluster
from docstore.resilience import check_health, failover_report, re_replicate


def make_cluster(docs=30):
    zones = {f"node-{i}": f"zone-{chr(ord('a') + i % 3)}" for i in range(5)}
    cluster = Cluster(list(zones), replication_factor=3, zones=zones)
    for i in range(docs):
        cluster.put(f"doc-{i}", f"value-{i}")
    return cluster


def test_health_clean_when_fully_replicated():
    assert check_health(make_cluster()) == []


def test_failure_flags_under_replicated_keys():
    cluster = make_cluster()
    cluster.fail_node("node-1")
    sick = check_health(cluster)
    assert sick  # node-1 held replicas, so some keys are under-replicated
    assert all(live < desired for _, live, desired in sick)
    assert all(desired == 3 for _, _, desired in sick)


def test_failover_report_readable_with_one_failure():
    cluster = make_cluster()
    cluster.fail_node("node-1")
    report = failover_report(cluster)
    assert len(report) == 30
    assert all(report.values())  # quorum (2 of 3) still live for every key


def test_failover_report_unreadable_with_two_replica_failures():
    cluster = make_cluster()
    cluster.put("target", "v")
    replicas = cluster.replica_set("target")
    cluster.fail_node(replicas[0])
    cluster.fail_node(replicas[1])
    report = failover_report(cluster)
    assert report["target"] is False


def test_repair_after_recovery_restores_health():
    cluster = make_cluster()
    cluster.fail_node("node-2")
    # Writes made during the outage miss the down node.
    for i in range(30, 45):
        cluster.put(f"doc-{i}", f"value-{i}")
    assert check_health(cluster)
    cluster.recover_node("node-2")
    assert re_replicate(cluster) > 0
    assert check_health(cluster) == []
    for i in range(45):
        assert cluster.get(f"doc-{i}") == f"value-{i}"
