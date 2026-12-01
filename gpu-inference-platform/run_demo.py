"""Demo: run a small inference platform end to end.

Two clusters (AWS us-east, GCP europe-west) with GPU nodes, a queue of
requests from two tenants, GPU-aware scheduling with a warm model,
cold-start estimates, usage metering, and a dual-routing migration
that shadows 25% of traffic to Workers AI.
"""

from inference_platform.clusters import Cluster, GpuNode, Inventory
from inference_platform.coldstart import ModelArtifact, NodeCache, PrewarmPlanner
from inference_platform.metering import Meter, UsageRecord
from inference_platform.migration import CompatAdapter, DualRouter
from inference_platform.observability import Metrics
from inference_platform.queue import InferenceRequest, RequestQueue
from inference_platform.scheduler import Scheduler


def build_inventory():
    inventory = Inventory()
    aws = Cluster(name="aws-use1", provider="aws", region="us-east-1")
    aws.add_node(GpuNode("aws-n1", "A100-80GB", 2, 80.0, used_memory_gib=40.0,
                         loaded_models={"llama-8b"}))
    aws.add_node(GpuNode("aws-n2", "L4-24GB", 4, 24.0))
    gcp = Cluster(name="gcp-euw1", provider="gcp", region="europe-west1")
    gcp.add_node(GpuNode("gcp-n1", "H100-80GB", 2, 80.0))
    inventory.add_cluster(aws)
    inventory.add_cluster(gcp)
    return inventory


def main():
    metrics = Metrics()
    inventory = build_inventory()
    caches = {
        "aws-n1": NodeCache("aws-n1", cached_layers={"base", "llama-8b"},
                            warm_models={"llama-8b"}),
        "aws-n2": NodeCache("aws-n2", cached_layers={"base"}),
        "gcp-n1": NodeCache("gcp-n1", cached_layers={"base"}),
    }
    artifacts = {
        "llama-8b": ModelArtifact("llama-8b", 4.0, 16.0),
        "mistral-7b": ModelArtifact("mistral-7b", 4.0, 14.0),
    }

    def cold_start(node_name, model):
        artifact = artifacts[model]
        return caches[node_name].cold_start_seconds(artifact, ["base", model])

    scheduler = Scheduler(inventory, cold_start_estimator=cold_start)
    queue = RequestQueue()
    for i, (tenant, model, memory) in enumerate([
        ("acme", "llama-8b", 16.0),
        ("globex", "mistral-7b", 14.0),
        ("acme", "mistral-7b", 14.0),
        ("globex", "llama-8b", 16.0),
    ]):
        queue.enqueue(InferenceRequest(
            request_id="req-%d" % (i + 1), tenant=tenant, model=model,
            memory_gib=memory, priority=5, arrived_at=float(i)))

    router = DualRouter(workers_ai_fraction=0.25, shadow_fraction=0.25)
    meter = Meter()
    while len(queue):
        request = queue.dequeue()
        decision = router.route(request.request_id)
        placement = scheduler.schedule(request, preferred_provider="aws")
        if placement is None:
            print("%s: no capacity, stays queued" % request.request_id)
            metrics.count("schedule.no_capacity")
            continue
        scheduler.place(request, placement)
        gpu_seconds = 12.5 if placement.warm else 12.5 + placement.cold_start_seconds
        meter.record(UsageRecord(
            request_id=request.request_id, tenant=request.tenant,
            model=request.model, gpu_seconds=gpu_seconds, tokens=512,
            provider=placement.provider))
        metrics.observe_latency("schedule", placement.cold_start_seconds)
        metrics.log("request.scheduled", request=request.request_id,
                    node=placement.node_name, warm=placement.warm,
                    target=decision.target)
        print("%s %s -> %s/%s warm=%s cold_start=%.1fs route=%s" % (
            request.request_id, request.model, placement.cluster_name,
            placement.node_name, placement.warm,
            placement.cold_start_seconds, decision.target))

    planner = PrewarmPlanner()
    print("Prewarm plan:", planner.plan(
        {"llama-8b": 42, "mistral-7b": 30, "qwen-4b": 9},
        already_warm={"llama-8b"}))
    print("Billing total: $%.4f" % meter.total_amount_usd())
    for line in meter.billing_lines():
        print("  %s / %s: %.1f gpu-s, %d tokens, $%.4f" % (
            line.tenant, line.model, line.gpu_seconds, line.tokens,
            line.amount_usd))
    print("Metrics:\n%s" % metrics.to_json())
    print("Compat adapter round trip:",
          CompatAdapter.round_trip_ok(
              {"input": "hello", "model_version": "v3"}))


if __name__ == "__main__":
    main()
