"""Reproducible Core Inference benchmark: recommendation, embedding, LLM.

One fixed workload per model kind on one hardware preset, each run
through its production export configs, printed as a table the same
way every run, so an optimisation is only claimed when the numbers
move:

- recommendation (rec-small): fp32 vs fp16 export, scored as
  candidates/second from the two-tower FLOPs and the hardware peak.
- embedding (embed-small): fp16 vs INT8 export, items/second from the
  per-item FLOPs at seq 128.
- LLM (glm-4b): FP16 vs INT8 decode throughput from the roofline
  profiler, batch 16, seq 2048.

All numbers are model outputs from seeded, synthetic inputs — not
measurements of real hardware or real Snap systems.
Run: ``python run_core_inference_benchmark.py``.
"""

from inference_optimizer.canary_serving import CanaryRollout, route
from inference_optimizer.export import (
    EMBEDDING_PRESETS,
    RECOMMENDATION_PRESETS,
    optimize_for_serving,
    plan_export,
)
from inference_optimizer.model import PRESETS
from inference_optimizer.profiler import HARDWARE_PRESETS, profile
from inference_optimizer.serving_monitor import LatencySLO

HARDWARE_NAME = "accel-80gb"
EMBED_SEQ_LEN = 128
LLM_BATCH = 16
LLM_SEQ_LEN = 2048


def _roofline_rate(flops, traffic_bytes, hardware):
    """Items/second from a roofline: latency is max(compute, memory)."""
    compute_s = flops / (hardware.peak_tflops * 1e12)
    memory_s = traffic_bytes / (hardware.bandwidth_gbs * 1e9)
    latency_s = max(compute_s, memory_s)
    return 1.0 / latency_s if latency_s > 0 else 0.0


def benchmark():
    """Run the export configs; return a list of (workload, config, rate) rows."""
    hardware = HARDWARE_PRESETS[HARDWARE_NAME]
    rows = []

    rec = RECOMMENDATION_PRESETS["rec-small"]
    for dtype, dtype_bytes in (("fp32", 4), ("fp16", 2)):
        plan = plan_export(rec.name, "recommendation",
                           rec.weight_gb(dtype_bytes=4), dtype, "onnx",
                           hardware_memory_gb=hardware.memory_gb,
                           max_artifact_gb=8.0)
        # One candidate: read both tower weights once, look up one user
        # and one item embedding row (fp32 tables).
        traffic = 2 * rec.tower_params * dtype_bytes + 2 * rec.embedding_dim * 4
        rate = _roofline_rate(rec.score_flops_per_candidate(), traffic, hardware)
        rows.append((f"recommendation {rec.name}", f"{dtype} export",
                     round(rate), "candidates/sec", plan.passes))

    emb = EMBEDDING_PRESETS["embed-small"]
    for dtype, dtype_bytes in (("fp16", 2), ("int8", 1)):
        opt = optimize_for_serving(emb.weight_gb(dtype_bytes=4), dtype)
        # One item: one forward pass; the weight read dominates traffic.
        rate = _roofline_rate(emb.flops_per_item(EMBED_SEQ_LEN),
                              emb.weight_bytes(dtype_bytes), hardware)
        rows.append((f"embedding {emb.name}", f"{dtype} export",
                     round(rate), "items/sec", opt["exported_gb"] <= 8.0))

    llm = PRESETS["glm-4b"]
    for dtype, dtype_bytes in (("fp16", 2), ("int8", 1)):
        result = profile(llm, hardware, LLM_BATCH, LLM_SEQ_LEN,
                         dtype_bytes=dtype_bytes)
        rows.append((f"llm {llm.name}", f"{dtype} decode",
                     result["throughput_tokens_per_sec"], "tokens/sec",
                     result["fits"]))
    return rows


def canary_demo():
    """A staged rollout demo: 5% -> 25% -> 100%, gated on latency."""
    slo = LatencySLO(p50_ms=40.0, p95_ms=80.0, p99_ms=120.0)
    rollout = CanaryRollout("rec-small", "2", slo, max_error_rate=0.01)
    # Seeded, synthetic per-request latencies for the candidate version.
    candidate_latencies = [22.0 + (i % 9) for i in range(100)]
    log = []
    while not rollout.is_fully_rolled_out:
        advanced, reason = rollout.advance(candidate_latencies, 0.004)
        log.append(reason)
        if not advanced:
            break
    routed = sum(1 for i in range(1000)
                 if route(f"req-{i}", rollout.traffic_share) == "candidate")
    return rollout, log, routed


def main():
    rows = benchmark()
    print(f"hardware={HARDWARE_NAME} (illustrative profile, synthetic models)")
    print(f"{'workload':<26} {'config':<14} {'rate':>12} {'unit':<15} {'gate':<6}")
    for workload, config, rate, unit, gate in rows:
        print(f"{workload:<26} {config:<14} {rate:>12,} {unit:<15} "
              f"{'pass' if gate else 'FAIL'}")
    rollout, log, routed = canary_demo()
    print("canary rollout rec-small v2:", "; ".join(log))
    print(f"canary at {rollout.stage}: {routed}/1000 sampled requests route "
          f"to the candidate")


if __name__ == "__main__":
    main()
