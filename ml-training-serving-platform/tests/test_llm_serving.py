"""Tests for ml_platform.llm_serving — LLM deployment, resource
management, batching, canary routing, autoscaling and batch tuning."""

import pytest

from ml_platform.llm_serving import (
    LLMDeployment,
    LLMModelSpec,
    LLMServingService,
    tune_batch_size,
)


def _spec(params_b=7.0, dtype="bf16", context_tokens=4096):
    return LLMModelSpec("open-llm-7b", params_b, dtype=dtype,
                        context_tokens=context_tokens)


def _service(memory_gb=500.0):
    return LLMServingService(total_gpu_memory_gb=memory_gb)


def _deployed(memory_gb=500.0, version="open-llm-7b-v1", **kwargs):
    service = _service(memory_gb)
    service.deploy(_spec(), version, **kwargs)
    return service


# --- Spec: weights, KV cache, GPU fit ---

def test_weights_gb_by_dtype():
    assert _spec(7.0, "fp16").weights_gb() == 14.0
    assert _spec(7.0, "bf16").weights_gb() == 14.0
    assert _spec(7.0, "int8").weights_gb() == 7.0
    assert _spec(7.0, "int4").weights_gb() == 3.5
    assert _spec(7.0, "fp32").weights_gb() == 28.0


def test_min_gpus_for_large_model():
    assert _spec(7.0).min_gpus() == 1
    # 70B fp16 = 140 GB weights -> 2 x 80 GB GPUs.
    assert _spec(70.0, "fp16").min_gpus() == 2
    # 70B int4 = 35 GB -> fits on one GPU.
    assert _spec(70.0, "int4").min_gpus() == 1


def test_kv_cache_scales_with_batch_and_length():
    spec = _spec(7.0)
    small = spec.kv_cache_gb(max_batch=1, max_tokens=512)
    assert small > 0
    assert spec.kv_cache_gb(max_batch=8, max_tokens=512) == pytest.approx(8 * small)
    assert spec.kv_cache_gb(max_batch=1, max_tokens=1024) == pytest.approx(2 * small)


def test_bad_spec_rejected():
    with pytest.raises(ValueError):
        LLMModelSpec("x", 0)
    with pytest.raises(ValueError):
        LLMModelSpec("x", 7.0, dtype="fp8")
    with pytest.raises(ValueError):
        LLMModelSpec("x", 7.0, context_tokens=0)


# --- Deployment: admission against the GPU-memory budget ---

def test_deploy_first_version_becomes_production():
    service = _deployed()
    assert service.production_version() == "open-llm-7b-v1"


def test_deploy_rejects_when_memory_does_not_fit():
    service = _service(memory_gb=20.0)
    # 7B bf16 weights (14 GB) + KV reserve for batch 8 x 512 tokens.
    with pytest.raises(ValueError, match="needs .* but only .* is free"):
        service.deploy(_spec(), "open-llm-7b-v1", replicas=2, max_batch_size=8)


def test_deploy_duplicate_version_rejected():
    service = _deployed()
    with pytest.raises(ValueError):
        service.deploy(_spec(), "open-llm-7b-v1")


def test_scale_up_rejected_without_free_memory():
    service = _deployed(memory_gb=40.0, replicas=1, max_batch_size=1, max_tokens=128)
    with pytest.raises(ValueError, match="no .* free|needs .* more"):
        service.scale("open-llm-7b-v1", 5)


def test_undeploy_production_rejected():
    service = _deployed()
    with pytest.raises(ValueError):
        service.undeploy("open-llm-7b-v1")


# --- Generation: deterministic, context-limited ---

def test_generate_is_deterministic():
    service = _deployed()
    first = service.generate("req-1", "summarize this listing for a buyer")
    second = service.generate("req-1", "summarize this listing for a buyer")
    assert first["text"] == second["text"]
    assert first["completion_tokens"] == second["completion_tokens"]
    assert first["ttft_ms"] > 0 and first["latency_ms"] > first["ttft_ms"]
    assert first["tokens_per_second"] > 0


def test_generate_caps_at_max_tokens():
    service = _deployed(max_tokens=10)
    result = service.generate("req-1", "hello world")
    assert result["completion_tokens"] <= 10


def test_generate_rejects_prompt_over_context_window():
    service = _deployed()
    long_prompt = "word " * 5000  # ~5000 tokens vs 4096 context
    with pytest.raises(ValueError, match="exceeds .* context window"):
        service.generate("req-1", long_prompt)
    assert service.errors == 1
    assert service.metrics()["error_rate"] == 1.0


def test_larger_model_is_slower():
    small = _deployed()
    small_result = small.generate("r", "hello world, please answer")
    big = LLMServingService(total_gpu_memory_gb=1000.0)
    big.deploy(LLMModelSpec("open-llm-70b", 70.0), "open-llm-70b-v1")
    big_result = big.generate("r", "hello world, please answer")
    assert big_result["latency_ms"] > small_result["latency_ms"]
    assert big_result["ttft_ms"] > small_result["ttft_ms"]


# --- Canary routing ---

def test_canary_routing_is_deterministic_per_request():
    service = _deployed()
    service.deploy(_spec(), "open-llm-7b-v2")
    service.start_canary("open-llm-7b-v2", share=0.5)
    # Same request id always routes the same way.
    first = service.generate("req-7", "hello world")["version"]
    second = service.generate("req-7", "hello world")["version"]
    assert first == second
    versions = {service.generate(f"req-{i}", "hello")["version"] for i in range(200)}
    assert versions == {"open-llm-7b-v1", "open-llm-7b-v2"}


def test_canary_requires_different_version_and_valid_share():
    service = _deployed()
    with pytest.raises(ValueError):
        service.start_canary("open-llm-7b-v1", share=0.1)
    service.deploy(_spec(), "open-llm-7b-v2")
    with pytest.raises(ValueError):
        service.start_canary("open-llm-7b-v2", share=0)
    with pytest.raises(ValueError):
        service.start_canary("open-llm-7b-v2", share=1.5)


def test_promote_moves_production_and_stops_canary():
    service = _deployed()
    service.deploy(_spec(), "open-llm-7b-v2")
    service.start_canary("open-llm-7b-v2", share=0.5)
    service.promote("open-llm-7b-v2")
    assert service.production_version() == "open-llm-7b-v2"
    assert service.canary_version is None


# --- Batching ---

def test_batch_generate_respects_max_batch_size():
    service = _deployed(max_batch_size=2)
    requests = [(f"req-{i}", "answer this question") for i in range(5)]
    results = service.batch_generate(requests)
    assert len(results) == 5
    assert all("error" not in r for r in results)
    assert service.requests == 5


def test_batch_generate_marks_context_overflow_per_request():
    service = _deployed(max_batch_size=4)
    requests = [("ok-1", "short prompt"),
                ("bad-1", "word " * 5000),
                ("ok-2", "another short prompt")]
    results = service.batch_generate(requests)
    assert results[1]["error"] == "context window exceeded"
    assert "error" not in results[0] and "error" not in results[2]
    assert service.errors == 1


def test_batch_latency_grows_with_batch_size():
    service = _deployed(max_batch_size=8)
    single = service.generate("s1", "answer this question now please")
    batched = service.batch_generate(
        [(f"b{i}", "answer this question now please") for i in range(8)])
    assert batched[0]["latency_ms"] > single["latency_ms"]


# --- Autoscaling and tuning ---

def test_autoscale_holds_when_latency_within_slo():
    service = _deployed(replicas=1)
    service.generate("r1", "hello world")
    decision = service.autoscale("open-llm-7b-v1", queue_depth=0, slo_p95_ms=100000)
    assert decision["action"] == "hold"


def test_autoscale_scales_up_on_slo_breach_with_queued_requests():
    service = _deployed(replicas=1)
    service.generate("r1", "hello world this is a longer prompt to serve")
    decision = service.autoscale("open-llm-7b-v1", queue_depth=5, slo_p95_ms=1)
    assert decision["action"] == "scale_up"
    assert service.deployments["open-llm-7b-v1"].replicas == 2


def test_autoscale_holds_when_no_memory_free():
    service = _deployed(memory_gb=15.0, replicas=1, max_batch_size=1, max_tokens=128)
    service.generate("r1", "hello world")
    decision = service.autoscale("open-llm-7b-v1", queue_depth=5, slo_p95_ms=1)
    assert decision["action"] == "hold"
    assert "no GPU memory" in decision["reason"]


def test_tune_batch_size_stays_within_slo():
    spec = _spec(7.0)
    tuned = tune_batch_size(spec, slo_p95_ms=5000)
    assert tuned["within_slo"] is True
    assert 1 <= tuned["batch_size"] <= 64
    assert tuned["tokens_per_second"] > 0


def test_tune_batch_size_reports_miss_when_slo_impossible():
    spec = _spec(70.0)
    tuned = tune_batch_size(spec, slo_p95_ms=1)
    assert tuned["within_slo"] is False
    assert tuned["batch_size"] == 1


def test_tune_batch_size_prefers_larger_batch_under_loose_slo():
    spec = _spec(7.0)
    tight = tune_batch_size(spec, slo_p95_ms=1500)
    loose = tune_batch_size(spec, slo_p95_ms=100000)
    assert loose["batch_size"] >= tight["batch_size"]
    assert loose["tokens_per_second"] >= tight["tokens_per_second"]


# --- Metrics ---

def test_metrics_reports_memory_and_percentiles():
    service = _deployed()
    service.generate("r1", "hello world")
    service.generate("r2", "another prompt here")
    metrics = service.metrics()
    assert metrics["requests"] == 2
    assert metrics["errors"] == 0
    assert metrics["tokens_generated"] > 0
    assert metrics["latency_ms"]["p50"] > 0
    assert metrics["ttft_ms"]["p50"] > 0
    assert metrics["gpu_memory_gb_used"] > 0
    assert metrics["gpu_memory_gb_free"] == pytest.approx(
        500.0 - metrics["gpu_memory_gb_used"])
    assert metrics["requests_by_version"] == {"open-llm-7b-v1": 2}
