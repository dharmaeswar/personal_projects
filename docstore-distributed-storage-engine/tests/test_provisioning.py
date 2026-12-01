import pytest

from docstore.cluster import Cluster
from docstore.provisioning import Provisioner


def make_provisioner():
    zones = {f"node-{i}": "zone-a" for i in range(5)}
    cluster = Cluster(list(zones), replication_factor=3, zones=zones)
    return Provisioner(cluster)


def test_create_collection_and_roundtrip():
    prov = make_provisioner()
    record = prov.create_collection("rides")
    assert record["name"] == "rides"
    assert record["replication_factor"] == 3
    prov.put("rides", "ride-1", '{"fare_cents": 1200}')
    assert prov.get("rides", "ride-1") == '{"fare_cents": 1200}'


def test_duplicate_collection_rejected():
    prov = make_provisioner()
    prov.create_collection("rides")
    with pytest.raises(ValueError):
        prov.create_collection("rides")


def test_unknown_collection_rejected():
    prov = make_provisioner()
    with pytest.raises(ValueError):
        prov.put("nope", "k", "v")
    with pytest.raises(ValueError):
        prov.get("nope", "k")


def test_scale_out_and_back_keeps_data():
    prov = make_provisioner()
    prov.create_collection("rides")
    for i in range(25):
        prov.put("rides", f"ride-{i}", f"fare-{i}")
    added = prov.add_node("node-5", "zone-c")
    assert added["node"] == "node-5"
    removed = prov.remove_node("node-5")
    assert removed["node"] == "node-5"
    for i in range(25):
        assert prov.get("rides", f"ride-{i}") == f"fare-{i}"


def test_capacity_report_adds_up():
    prov = make_provisioner()
    prov.create_collection("rides")
    for i in range(20):
        prov.put("rides", f"ride-{i}", "x" * 10)
    report = prov.capacity_report()
    assert report["total_nodes"] == 5
    assert report["live_nodes"] == 5
    assert report["collections"] == ["rides"]
    per_node_docs = sum(e["docs"] for e in report["nodes"].values())
    assert per_node_docs == report["total_docs"] == 20 * 3  # RF 3
    assert report["total_bytes"] == 20 * 3 * 10
