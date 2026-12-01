from inference_platform.clusters import Cluster, GpuNode, Inventory
from inference_platform.queue import InferenceRequest
from inference_platform.scheduler import Scheduler


def build_inventory():
    inv = Inventory()
    aws = Cluster("aws-use1", "aws", "us-east-1")
    aws.add_node(GpuNode("aws-n1", "A100-80GB", 2, 80.0, used_memory_gib=40.0,
                         loaded_models={"llama-8b"}))
    aws.add_node(GpuNode("aws-n2", "L4-24GB", 4, 24.0))
    gcp = Cluster("gcp-euw1", "gcp", "europe-west1")
    gcp.add_node(GpuNode("gcp-n1", "H100-80GB", 2, 80.0))
    inv.add_cluster(aws)
    inv.add_cluster(gcp)
    return inv


def request(model="llama-8b", memory=16.0):
    return InferenceRequest("r1", "acme", model, memory)


def test_prefers_warm_node():
    scheduler = Scheduler(build_inventory())
    placement = scheduler.schedule(request())
    assert placement is not None
    assert placement.node_name == "aws-n1"
    assert placement.warm is True
    assert placement.cold_start_seconds == 0.0


def test_cold_placement_picks_least_utilized():
    scheduler = Scheduler(build_inventory())
    # mistral-7b is warm nowhere; aws-n2 and gcp-n1 are both empty (0% used),
    # so the name tie-break picks aws-n2.
    placement = scheduler.schedule(request(model="mistral-7b", memory=14.0))
    assert placement.node_name == "aws-n2"
    assert placement.warm is False


def test_preferred_provider_honored_when_it_fits():
    scheduler = Scheduler(build_inventory())
    placement = scheduler.schedule(
        request(model="mistral-7b", memory=14.0), preferred_provider="aws")
    assert placement.provider == "aws"
    assert placement.node_name == "aws-n2"


def test_preferred_provider_falls_back_when_it_cannot_fit():
    scheduler = Scheduler(build_inventory())
    # 130 GiB fits no AWS node (aws-n1 free 120, aws-n2 free 96) but fits gcp-n1.
    placement = scheduler.schedule(
        request(model="huge", memory=130.0), preferred_provider="aws")
    assert placement is not None
    assert placement.provider == "gcp"
    assert placement.node_name == "gcp-n1"


def test_no_fit_returns_none():
    scheduler = Scheduler(build_inventory())
    assert scheduler.schedule(request(model="huge", memory=500.0)) is None


def test_place_reserves_memory_for_cold():
    inv = build_inventory()
    scheduler = Scheduler(inv)
    placement = scheduler.schedule(request(model="mistral-7b", memory=14.0))
    scheduler.place(request(model="mistral-7b", memory=14.0), placement)
    node = next(n for n in inv.all_nodes() if n.name == placement.node_name)
    assert node.used_memory_gib == 14.0
    assert "mistral-7b" in node.loaded_models


def test_place_warm_reserves_nothing():
    inv = build_inventory()
    scheduler = Scheduler(inv)
    placement = scheduler.schedule(request())
    before = next(n for n in inv.all_nodes() if n.name == "aws-n1").used_memory_gib
    scheduler.place(request(), placement)
    after = next(n for n in inv.all_nodes() if n.name == "aws-n1").used_memory_gib
    assert before == after


def test_cold_start_estimator_flows_through():
    scheduler = Scheduler(build_inventory(),
                          cold_start_estimator=lambda n, m: 7.5)
    placement = scheduler.schedule(request(model="mistral-7b", memory=14.0))
    assert placement.cold_start_seconds == 7.5
