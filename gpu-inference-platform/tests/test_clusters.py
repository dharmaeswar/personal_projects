from inference_platform.clusters import Cluster, GpuNode, Inventory


def make_node(name="n1"):
    return GpuNode(name, "A100-80GB", 2, 80.0)


def test_free_memory_and_utilization():
    node = GpuNode("n1", "A100-80GB", 2, 80.0, used_memory_gib=40.0)
    assert node.free_memory_gib == 120.0
    assert node.utilization == 0.25


def test_can_fit_boundary():
    node = make_node()
    assert node.can_fit(160.0)
    assert not node.can_fit(160.1)


def test_place_and_release():
    node = make_node()
    node.place("llama-8b", 16.0)
    assert node.used_memory_gib == 16.0
    assert "llama-8b" in node.loaded_models
    node.release("llama-8b", 16.0)
    assert node.used_memory_gib == 0.0
    assert "llama-8b" not in node.loaded_models


def test_place_overcommit_raises():
    node = make_node()
    try:
        node.place("big", 200.0)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")


def test_cluster_totals_and_fit():
    cluster = Cluster("c1", "aws", "us-east-1")
    cluster.add_node(GpuNode("n1", "A100-80GB", 1, 80.0, used_memory_gib=70.0))
    cluster.add_node(GpuNode("n2", "L4-24GB", 4, 24.0))
    assert cluster.total_gpu_memory_gib == 176.0
    assert len(cluster.nodes_that_fit(20.0)) == 1  # only n2 fits


def test_inventory_warm_nodes_and_providers():
    inv = Inventory()
    cluster = Cluster("c1", "aws", "us-east-1")
    cluster.add_node(GpuNode("n1", "A100-80GB", 1, 80.0,
                             loaded_models={"llama-8b"}))
    inv.add_cluster(cluster)
    assert [n.name for n in inv.warm_nodes("llama-8b")] == ["n1"]
    assert inv.warm_nodes("other") == []
    assert inv.providers() == ["aws"]


def test_duplicate_cluster_rejected():
    inv = Inventory()
    inv.add_cluster(Cluster("c1", "aws", "us-east-1"))
    try:
        inv.add_cluster(Cluster("c1", "gcp", "europe-west1"))
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")
