"""LLM Inference Optimizer.

A small, self-contained toolkit for the work an inference-optimization
engineer does before a model ships on an accelerator: size a model and its
KV cache, quantize weights and check the accuracy cost, plan tensor-parallel
sharding, cost-model kernels with a roofline, and simulate continuous
batching to get latency and throughput numbers.

Everything here is a model of the problem, not a claim about real hardware:
model shapes are presets, hardware profiles are illustrative, and the
"kernels" are small pure-Python reference implementations used to check
correctness of a tiled layout against a naive one. No real accelerator,
no real model weights, no real customer data. Python standard library only.
"""

from .model import ModelConfig, PRESETS
from .quantization import quantize_int8, dequantize_int8
from .distillation import kd_loss, softmax, train_student, make_synthetic_dataset
from .pruning import magnitude_prune, prune_gate, sparsity, structured_prune_rows
from .sharding import plan_tensor_parallel
from .batching import InferenceRequest, simulate
from .speculative import (
    SpeculativeConfig,
    SpeculativeResult,
    acceptance_gate,
    compare_lookaheads,
    expected_tokens_per_pass,
    simulate_speculative,
)
from .profiler import HardwareProfile, HARDWARE_PRESETS, profile
from .serving_monitor import (
    LatencySLO,
    ServingSnapshot,
    check_latency,
    compare_outputs,
    investigate_discrepancy,
)
from .export import (
    EMBEDDING_PRESETS,
    RECOMMENDATION_PRESETS,
    EmbeddingModel,
    ExportPlan,
    RecommendationModel,
    optimize_for_serving,
    plan_export,
)
from .canary_serving import CanaryRollout, compare_versions, route

__all__ = [
    "ModelConfig",
    "PRESETS",
    "quantize_int8",
    "dequantize_int8",
    "kd_loss",
    "softmax",
    "train_student",
    "make_synthetic_dataset",
    "magnitude_prune",
    "prune_gate",
    "sparsity",
    "structured_prune_rows",
    "plan_tensor_parallel",
    "InferenceRequest",
    "simulate",
    "SpeculativeConfig",
    "SpeculativeResult",
    "acceptance_gate",
    "compare_lookaheads",
    "expected_tokens_per_pass",
    "simulate_speculative",
    "HardwareProfile",
    "HARDWARE_PRESETS",
    "profile",
    "LatencySLO",
    "ServingSnapshot",
    "check_latency",
    "compare_outputs",
    "investigate_discrepancy",
    "EMBEDDING_PRESETS",
    "RECOMMENDATION_PRESETS",
    "EmbeddingModel",
    "ExportPlan",
    "RecommendationModel",
    "optimize_for_serving",
    "plan_export",
    "CanaryRollout",
    "compare_versions",
    "route",
]
