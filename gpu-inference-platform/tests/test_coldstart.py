from inference_platform.coldstart import (
    ModelArtifact, NodeCache, PrewarmPlanner)


def artifact():
    return ModelArtifact("llama-8b", image_size_gib=4.0, weights_size_gib=16.0)


def test_warm_model_zero_cold_start():
    cache = NodeCache("n1", warm_models={"llama-8b"})
    assert cache.cold_start_seconds(artifact(), ["base", "llama-8b"]) == 0.0


def test_cold_start_counts_only_missing_layers():
    # Both layers missing: pull 4 GiB at 0.5 GiB/s = 8s, load 16 GiB * 0.5 = 8s.
    cache = NodeCache("n1", pull_bandwidth_gib_per_s=0.5)
    assert cache.cold_start_seconds(artifact(), ["base", "llama-8b"]) == 16.0
    # Base layer cached: only half the image is pulled -> 4s pull + 8s load.
    cache2 = NodeCache("n1", cached_layers={"base"},
                       pull_bandwidth_gib_per_s=0.5)
    assert cache2.cold_start_seconds(artifact(), ["base", "llama-8b"]) == 12.0


def test_mark_warm_then_cold_start_is_zero():
    cache = NodeCache("n1")
    assert not cache.is_warm("llama-8b")
    cache.mark_warm("llama-8b", ["base", "llama-8b"])
    assert cache.is_warm("llama-8b")
    assert cache.cold_start_seconds(artifact(), ["base", "llama-8b"]) == 0.0


def test_prewarm_ranks_by_demand_and_skips_warm():
    planner = PrewarmPlanner(max_prewarm=2)
    plan = planner.plan(
        {"llama-8b": 42, "mistral-7b": 30, "qwen-4b": 9},
        already_warm={"llama-8b"},
    )
    assert plan == ["mistral-7b", "qwen-4b"]


def test_prewarm_respects_max():
    planner = PrewarmPlanner(max_prewarm=1)
    assert planner.plan({"a": 5, "b": 4, "c": 3}, already_warm=set()) == ["a"]


def test_prewarm_empty_when_all_warm():
    planner = PrewarmPlanner()
    assert planner.plan({"a": 5}, already_warm={"a"}) == []
