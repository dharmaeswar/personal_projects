"""Model export and optimization for production serving.

The Core Inference half of the pipeline: take a trained model — a
recommendation model, an embedding-generation model, or a self-hosted
LLM — and prepare it for efficient production use. That means choosing
an export dtype and runtime, checking the exported artifact actually
fits the serving hardware and the size budget, and recording an
artifact manifest (name, version, dtype, runtime, size, checksum) so
the serving deployment can verify it received exactly the artifact
that was exported.

Everything is a model of the problem, not a claim about real hardware
or real Snap systems: sizes come from the shapes the caller supplies,
the speedup factors are the textbook memory-traffic ratios (INT8
halves the weight traffic of FP16), and no real model weights are
loaded or exported. Python standard library only.
"""

import hashlib
import json
from dataclasses import dataclass, field

GIB = 1024 ** 3

# dtype name -> bytes per weight. Only these are supported for export.
SUPPORTED_DTYPES = {"fp32": 4, "fp16": 2, "bf16": 2, "int8": 1}

# Export runtimes the serving fleet accepts.
SUPPORTED_RUNTIMES = {"onnx", "tensorrt", "torchscript"}

# Model kinds the Core Inference stack serves.
MODEL_KINDS = {"recommendation", "embedding", "llm"}


@dataclass(frozen=True)
class RecommendationModel:
    """Two-tower recommendation model: a user tower and an item tower.

    ``num_users`` / ``num_items`` size the embedding tables (stored in
    fp32); the towers are small MLPs of ``tower_layers`` layers of width
    ``tower_hidden``. Scoring one candidate is one user-tower pass plus
    one item-tower pass plus a dot product over ``embedding_dim``.
    """

    name: str
    num_users: int
    num_items: int
    embedding_dim: int
    tower_hidden: int = 128
    tower_layers: int = 2

    def __post_init__(self):
        if self.num_users <= 0 or self.num_items <= 0:
            raise ValueError("num_users and num_items must be positive")
        if self.embedding_dim <= 0 or self.tower_hidden <= 0:
            raise ValueError("embedding_dim and tower_hidden must be positive")
        if self.tower_layers <= 0:
            raise ValueError("tower_layers must be positive")

    @property
    def embedding_table_bytes(self) -> int:
        """Embedding tables, fp32: one row per user and per item."""
        return (self.num_users + self.num_items) * self.embedding_dim * 4

    @property
    def tower_params(self) -> int:
        """One tower: input projection plus (layers - 1) square layers."""
        first = self.embedding_dim * self.tower_hidden
        rest = (self.tower_layers - 1) * self.tower_hidden * self.tower_hidden
        return first + rest

    def weight_bytes(self, dtype_bytes: int = 2) -> int:
        """Tower weights in ``dtype_bytes`` plus the fp32 tables."""
        return self.embedding_table_bytes + 2 * self.tower_params * dtype_bytes

    def weight_gb(self, dtype_bytes: int = 2) -> float:
        return self.weight_bytes(dtype_bytes) / GIB

    def score_flops_per_candidate(self) -> int:
        """~2 FLOPs per multiply-add across both towers and the dot."""
        return 2 * (2 * self.tower_params) + 2 * self.embedding_dim


@dataclass(frozen=True)
class EmbeddingModel:
    """Embedding-generation model: a transformer backbone plus pooling.

    The backbone is described by its shape (layers, hidden, vocab) and
    the pooled output has ``embedding_dim`` dimensions. One item costs
    one forward pass over ``seq_len`` tokens; the embedding itself is
    ``embedding_dim`` fp32 values.
    """

    name: str
    layers: int
    hidden: int
    vocab: int
    embedding_dim: int
    pooling: str = "mean"
    dtype_bytes: int = 2

    def __post_init__(self):
        if self.layers <= 0 or self.hidden <= 0 or self.vocab <= 0:
            raise ValueError("layers, hidden and vocab must be positive")
        if self.embedding_dim <= 0:
            raise ValueError("embedding_dim must be positive")
        if self.pooling not in ("mean", "cls", "last"):
            raise ValueError("pooling must be mean, cls or last")
        if self.dtype_bytes not in (1, 2, 4):
            raise ValueError("dtype_bytes must be 1, 2 or 4")

    def param_count(self) -> int:
        per_layer = 4 * self.hidden * self.hidden + 3 * self.hidden * (4 * self.hidden)
        return self.vocab * self.hidden + self.layers * per_layer + self.hidden

    def weight_bytes(self, dtype_bytes=None) -> int:
        db = dtype_bytes if dtype_bytes is not None else self.dtype_bytes
        return self.param_count() * db

    def weight_gb(self, dtype_bytes=None) -> float:
        return self.weight_bytes(dtype_bytes) / GIB

    def embedding_bytes(self) -> int:
        """One pooled embedding, fp32."""
        return self.embedding_dim * 4

    def flops_per_item(self, seq_len: int) -> int:
        """~2 * params per token, times the sequence length."""
        if seq_len <= 0:
            raise ValueError("seq_len must be positive")
        return 2 * self.param_count() * seq_len


# Illustrative serving shapes for the benchmark: a mid-size
# recommendation model and an embedding model, both synthetic.
RECOMMENDATION_PRESETS = {
    "rec-small": RecommendationModel("rec-small", num_users=200_000,
                                     num_items=500_000, embedding_dim=64),
    "rec-large": RecommendationModel("rec-large", num_users=2_000_000,
                                     num_items=10_000_000, embedding_dim=128,
                                     tower_hidden=256, tower_layers=3),
}

EMBEDDING_PRESETS = {
    "embed-small": EmbeddingModel("embed-small", layers=12, hidden=768,
                                  vocab=30522, embedding_dim=768),
    "embed-base": EmbeddingModel("embed-base", layers=24, hidden=1024,
                                 vocab=50257, embedding_dim=1024),
}


@dataclass(frozen=True)
class ExportPlan:
    """One export decision: artifact, size, and the gates it passed."""

    model_name: str
    kind: str
    runtime: str
    dtype: str
    artifact_size_gb: float
    checksum: str
    checks: tuple  # (check name, passed, detail) triples
    version: str = "1"

    @property
    def passes(self) -> bool:
        return all(passed for _, passed, _ in self.checks)

    @property
    def failed_checks(self):
        return [name for name, passed, _ in self.checks if not passed]


def _checksum(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def plan_export(model_name, kind, weight_gb_fp32, dtype, runtime, *,
                hardware_memory_gb, max_artifact_gb, version="1"):
    """Plan exporting ``model_name`` for production serving.

    ``weight_gb_fp32`` is the model size in fp32; the exported artifact
    is that size scaled by the dtype (INT8 quarters it, FP16 halves
    it). The plan runs four gates — supported dtype, supported
    runtime, artifact fits the serving hardware memory, artifact
    under the size budget — and only a plan that passes every gate
    may be shipped. Returns an :class:`ExportPlan`.
    """
    if kind not in MODEL_KINDS:
        raise ValueError(f"kind must be one of {sorted(MODEL_KINDS)}")
    if weight_gb_fp32 <= 0:
        raise ValueError("weight_gb_fp32 must be positive")
    if hardware_memory_gb <= 0 or max_artifact_gb <= 0:
        raise ValueError("hardware_memory_gb and max_artifact_gb must be positive")

    dtype_ok = dtype in SUPPORTED_DTYPES
    runtime_ok = runtime in SUPPORTED_RUNTIMES
    artifact_gb = weight_gb_fp32 * (SUPPORTED_DTYPES.get(dtype, 4) / 4.0)
    fits_hardware = artifact_gb <= hardware_memory_gb
    under_budget = artifact_gb <= max_artifact_gb
    checks = (
        ("dtype supported", dtype_ok,
         dtype if dtype_ok else f"unsupported dtype {dtype}"),
        ("runtime supported", runtime_ok,
         runtime if runtime_ok else f"unsupported runtime {runtime}"),
        ("fits serving hardware", fits_hardware,
         f"{artifact_gb:.3f} GiB vs {hardware_memory_gb} GiB"),
        ("under artifact size budget", under_budget,
         f"{artifact_gb:.3f} GiB vs {max_artifact_gb} GiB budget"),
    )
    manifest = {
        "model": model_name, "kind": kind, "runtime": runtime,
        "dtype": dtype, "version": version,
        "artifact_size_gb": round(artifact_gb, 3),
    }
    return ExportPlan(
        model_name=model_name, kind=kind, runtime=runtime, dtype=dtype,
        artifact_size_gb=round(artifact_gb, 3),
        checksum=_checksum(manifest), checks=checks, version=version,
    )


def optimize_for_serving(weight_gb_fp32, dtype):
    """Quantization trade-off for one model: size and memory-bound speed.

    The speedup factor is the weight-traffic ratio against fp32 —
    serving at these sizes is memory-bound, so halving the bytes read
    per token roughly doubles the memory-bound throughput. It is a
    cost-model estimate, not a measurement, and it says nothing about
    accuracy: the INT8 accuracy gate in ``quantization`` still decides
    whether the model may serve in INT8.
    """
    if dtype not in SUPPORTED_DTYPES:
        raise ValueError(f"unsupported dtype {dtype}")
    if weight_gb_fp32 <= 0:
        raise ValueError("weight_gb_fp32 must be positive")
    bytes_per_weight = SUPPORTED_DTYPES[dtype]
    return {
        "dtype": dtype,
        "exported_gb": round(weight_gb_fp32 * bytes_per_weight / 4.0, 3),
        "memory_traffic_factor": round(4.0 / bytes_per_weight, 2),
        "note": "speedup is a memory-traffic estimate; accuracy gate still applies",
    }
