"""LLM serving infrastructure: deployment, resource management, continuous
batching, canary rollout, autoscaling and batch-size tuning for
open-source large language models.

This is the serving layer the classic-ML `serving.py` does not cover: an
LLM deployment is a weights + KV-cache reservation on GPU memory, not a
small pickled classifier. The module models that explicitly — weights
size from parameter count and dtype, KV cache from the transformer shape
(layers x hidden size), admission against a fixed GPU-memory budget —
and simulates generation deterministically so the whole thing runs on
the standard library and is fully testable.

Everything here is a simulation: no real model weights are loaded, no
real GPU is used, and the "generated" text is a deterministic
pseudo-completion derived from the prompt hash. Token counts use a
word-count estimate (one word ~= one token). Latency constants are a
documented hardware model, not measurements — prefill and decode time
scale with model size and batch size the way real serving stacks
behave, but the absolute numbers are illustrative.
"""

import hashlib
import math

# Simulated hardware model: one GPU holds 80 GB (same assumption as
# distributed_training.parallel_plan).
GPU_MEMORY_GB = 80.0
# Bytes per parameter by dtype.
BYTES_PER_PARAM = {"fp16": 2.0, "bf16": 2.0, "fp32": 4.0, "int8": 1.0, "int4": 0.5}
# Latency model, milliseconds per token for a 7B-equivalent model.
# Prefill is cheap per token (parallel over the prompt); decode is one
# autoregressive step per token and grows with batch size.
PREFILL_MS_PER_TOKEN = 0.35
DECODE_MS_PER_TOKEN = 9.0
DECODE_BATCH_PENALTY = 0.02  # +2% decode time per extra request in the batch
# Known open-source shapes (layers, hidden size) for common model sizes.
KNOWN_SHAPES = {7.0: (32, 4096), 8.0: (32, 4096), 13.0: (40, 5120), 70.0: (80, 8192)}

# Fixed vocabulary for deterministic pseudo-completions.
_VOCAB = (
    "the model returns a concise answer based on the request context "
    "and available evidence with a clear summary and next steps"
).split()


def _size_factor(params_b):
    """Latency scales with model size relative to a 7B model."""
    return params_b / 7.0


class LLMModelSpec:
    """An open-source LLM as a serving candidate.

    ``params_b`` is billions of parameters; ``dtype`` sets the weight
    bytes per parameter. ``context_tokens`` is the model's context
    window. ``num_layers`` / ``hidden_size`` default to the known shape
    for the closest common model size and are only used for the KV-cache
    estimate.
    """

    def __init__(self, name, params_b, dtype="bf16", context_tokens=4096,
                 num_layers=None, hidden_size=None):
        if params_b <= 0:
            raise ValueError("params_b must be positive")
        if dtype not in BYTES_PER_PARAM:
            raise ValueError(f"unsupported dtype {dtype}; use one of {sorted(BYTES_PER_PARAM)}")
        if context_tokens <= 0:
            raise ValueError("context_tokens must be positive")
        self.name = name
        self.params_b = float(params_b)
        self.dtype = dtype
        self.context_tokens = int(context_tokens)
        if num_layers is None or hidden_size is None:
            closest = min(KNOWN_SHAPES, key=lambda p: abs(p - self.params_b))
            num_layers, hidden_size = KNOWN_SHAPES[closest]
        self.num_layers = int(num_layers)
        self.hidden_size = int(hidden_size)

    def weights_gb(self):
        """GPU memory for the weights alone."""
        return self.params_b * BYTES_PER_PARAM[self.dtype]

    def kv_bytes_per_token(self):
        """KV cache bytes for one token: K and V, fp16, per layer."""
        return 2 * self.num_layers * self.hidden_size * 2

    def kv_cache_gb(self, max_batch, max_tokens):
        """KV cache reservation for a full batch at full length."""
        return self.kv_bytes_per_token() * max_batch * max_tokens / 1e9

    def min_gpus(self):
        """GPUs needed to hold the weights (80 GB each)."""
        return max(1, math.ceil(self.weights_gb() / GPU_MEMORY_GB))

    def to_dict(self):
        return {
            "name": self.name, "params_b": self.params_b, "dtype": self.dtype,
            "context_tokens": self.context_tokens,
            "num_layers": self.num_layers, "hidden_size": self.hidden_size,
        }


class LLMDeployment:
    """One deployed LLM version: spec + serving configuration."""

    def __init__(self, spec, version, replicas=1, max_batch_size=8,
                 max_tokens=512):
        if replicas < 1:
            raise ValueError("replicas must be at least 1")
        if max_batch_size < 1:
            raise ValueError("max_batch_size must be at least 1")
        if max_tokens < 1:
            raise ValueError("max_tokens must be at least 1")
        self.spec = spec
        self.version = version
        self.replicas = replicas
        self.max_batch_size = max_batch_size
        self.max_tokens = max_tokens
        self.kv_reserve_gb = spec.kv_cache_gb(max_batch_size, max_tokens)

    def memory_gb_per_replica(self):
        return self.spec.weights_gb() + self.kv_reserve_gb

    def total_memory_gb(self):
        return self.memory_gb_per_replica() * self.replicas

    def to_dict(self):
        return {
            "version": self.version, "replicas": self.replicas,
            "max_batch_size": self.max_batch_size, "max_tokens": self.max_tokens,
            "kv_reserve_gb": round(self.kv_reserve_gb, 3),
            "memory_gb_per_replica": round(self.memory_gb_per_replica(), 3),
            "spec": self.spec.to_dict(),
        }


def _prompt_tokens(prompt):
    """Token estimate for a prompt: one word ~= one token."""
    return max(1, len(prompt.split()))


def _completion_tokens(prompt, version, max_tokens):
    """Deterministic completion length: 8-31 tokens, capped by max_tokens."""
    digest = int(hashlib.sha256(f"{version}|{prompt}".encode()).hexdigest(), 16)
    return min(max_tokens, 8 + digest % 24)


def _completion_text(prompt, version, n_tokens):
    """Deterministic pseudo-completion from the prompt hash."""
    digest = int(hashlib.sha256(f"{version}|{prompt}".encode()).hexdigest(), 16)
    words = [_VOCAB[(digest // (i + 1)) % len(_VOCAB)] for i in range(n_tokens)]
    return " ".join(words)


def _latency_ms(spec, prompt_tokens, completion_tokens, batch_size=1):
    """Simulated (TTFT, total latency) for one request in a batch."""
    factor = _size_factor(spec.params_b)
    ttft = prompt_tokens * PREFILL_MS_PER_TOKEN * factor
    decode_per_token = DECODE_MS_PER_TOKEN * factor * (
        1 + DECODE_BATCH_PENALTY * (batch_size - 1))
    return ttft, ttft + completion_tokens * decode_per_token


class LLMServingService:
    """Serving plane for LLM deployments on a fixed GPU-memory budget.

    Deployments are admitted only when their weights + KV-cache
    reservation fits the remaining budget. Requests route to the
    production version, or deterministically to a canary version by
    request id (same routing rule as serving.ServingService). Metrics
    track time-to-first-token, latency percentiles and throughput.
    """

    def __init__(self, total_gpu_memory_gb):
        if total_gpu_memory_gb <= 0:
            raise ValueError("total_gpu_memory_gb must be positive")
        self.total_gpu_memory_gb = float(total_gpu_memory_gb)
        self.deployments = {}
        self.production = None
        self.canary_version = None
        self.canary_share = 0.0
        self.requests = 0
        self.errors = 0
        self.ttft_ms = []
        self.latencies_ms = []
        self.tokens_generated = 0
        self.requests_by_version = {}

    def _used_memory_gb(self):
        return sum(d.total_memory_gb() for d in self.deployments.values())

    def free_memory_gb(self):
        return self.total_gpu_memory_gb - self._used_memory_gb()

    def deploy(self, spec, version, replicas=1, max_batch_size=8,
               max_tokens=512):
        """Admit a deployment; raises if it does not fit the budget."""
        if version in self.deployments:
            raise ValueError(f"version {version} already deployed")
        deployment = LLMDeployment(spec, version, replicas,
                                   max_batch_size, max_tokens)
        if deployment.total_memory_gb() > self.free_memory_gb():
            raise ValueError(
                f"{version} needs {deployment.total_memory_gb():.1f} GB but only "
                f"{self.free_memory_gb():.1f} GB is free")
        self.deployments[version] = deployment
        if self.production is None:
            self.production = version
        return deployment

    def undeploy(self, version):
        if version not in self.deployments:
            raise ValueError(f"unknown version {version}")
        if version == self.production:
            raise ValueError("cannot undeploy the production version")
        if version == self.canary_version:
            self.stop_canary()
        del self.deployments[version]

    def promote(self, version):
        if version not in self.deployments:
            raise ValueError(f"unknown version {version}")
        self.production = version
        self.stop_canary()
        return version

    def production_version(self):
        return self.production

    def start_canary(self, version, share=0.1):
        if version not in self.deployments:
            raise ValueError(f"unknown version {version}")
        if version == self.production:
            raise ValueError("canary must differ from production")
        if not 0 < share <= 1:
            raise ValueError("canary share must be in (0, 1]")
        self.canary_version = version
        self.canary_share = share

    def stop_canary(self):
        self.canary_version = None
        self.canary_share = 0.0

    def _route(self, request_id):
        if not self.canary_version or self.canary_share <= 0:
            return self.production
        digest = int(hashlib.sha256(str(request_id).encode()).hexdigest(), 16)
        return self.canary_version if (digest % 100) < self.canary_share * 100 else self.production

    def scale(self, version, replicas):
        """Change replica count; raises if the new size busts the budget."""
        if version not in self.deployments:
            raise ValueError(f"unknown version {version}")
        if replicas < 1:
            raise ValueError("replicas must be at least 1")
        deployment = self.deployments[version]
        extra = (replicas - deployment.replicas) * deployment.memory_gb_per_replica()
        if extra > self.free_memory_gb():
            raise ValueError(
                f"scaling {version} to {replicas} replicas needs "
                f"{extra:.1f} GB more but only {self.free_memory_gb():.1f} GB is free")
        deployment.replicas = replicas
        return deployment

    def generate(self, request_id, prompt, max_tokens=None):
        """Serve one completion. Raises ValueError (and counts an error)
        when the prompt plus the requested completion exceed the model's
        context window."""
        version = self._route(request_id)
        deployment = self.deployments[version]
        spec = deployment.spec
        wanted = max_tokens if max_tokens is not None else deployment.max_tokens
        wanted = min(wanted, deployment.max_tokens)
        prompt_n = _prompt_tokens(prompt)
        if prompt_n + wanted > spec.context_tokens:
            self.requests += 1
            self.errors += 1
            raise ValueError(
                f"prompt ({prompt_n} tokens) + {wanted} completion tokens exceeds "
                f"{spec.name} context window of {spec.context_tokens}")
        n_tokens = _completion_tokens(prompt, version, wanted)
        ttft, latency = _latency_ms(spec, prompt_n, n_tokens)
        self.requests += 1
        self.ttft_ms.append(ttft)
        self.latencies_ms.append(latency)
        self.tokens_generated += n_tokens
        self.requests_by_version[version] = self.requests_by_version.get(version, 0) + 1
        return {
            "request_id": request_id,
            "version": version,
            "text": _completion_text(prompt, version, n_tokens),
            "prompt_tokens": prompt_n,
            "completion_tokens": n_tokens,
            "ttft_ms": round(ttft, 2),
            "latency_ms": round(latency, 2),
            "tokens_per_second": round(n_tokens / (latency / 1000.0), 1),
        }

    def batch_generate(self, requests, max_tokens=None):
        """Serve a list of (request_id, prompt) pairs with continuous
        batching: requests are grouped up to the production deployment's
        max batch size, and decode time grows with the batch size."""
        if not requests:
            return []
        version = self.production
        deployment = self.deployments[version]
        spec = deployment.spec
        results = []
        for start in range(0, len(requests), deployment.max_batch_size):
            batch = requests[start:start + deployment.max_batch_size]
            for request_id, prompt in batch:
                wanted = max_tokens if max_tokens is not None else deployment.max_tokens
                wanted = min(wanted, deployment.max_tokens)
                prompt_n = _prompt_tokens(prompt)
                if prompt_n + wanted > spec.context_tokens:
                    self.requests += 1
                    self.errors += 1
                    results.append({"request_id": request_id, "version": version,
                                    "error": "context window exceeded"})
                    continue
                n_tokens = _completion_tokens(prompt, version, wanted)
                ttft, latency = _latency_ms(spec, prompt_n, n_tokens, len(batch))
                self.requests += 1
                self.ttft_ms.append(ttft)
                self.latencies_ms.append(latency)
                self.tokens_generated += n_tokens
                self.requests_by_version[version] = self.requests_by_version.get(version, 0) + 1
                results.append({
                    "request_id": request_id,
                    "version": version,
                    "text": _completion_text(prompt, version, n_tokens),
                    "prompt_tokens": prompt_n,
                    "completion_tokens": n_tokens,
                    "ttft_ms": round(ttft, 2),
                    "latency_ms": round(latency, 2),
                    "tokens_per_second": round(n_tokens / (latency / 1000.0), 1),
                })
        return results

    def autoscale(self, version, queue_depth, slo_p95_ms):
        """One autoscaling decision for a deployment.

        Adds a replica when p95 latency breaches the SLO and memory
        allows; removes one when p95 is under half the SLO and more
        than one replica is running; otherwise holds. Returns the
        decision taken.
        """
        from .eval_pipeline import latency_percentiles

        if version not in self.deployments:
            raise ValueError(f"unknown version {version}")
        deployment = self.deployments[version]
        p95 = latency_percentiles(self.latencies_ms).get("p95") if self.latencies_ms else 0.0
        if p95 > slo_p95_ms and queue_depth > 0:
            try:
                self.scale(version, deployment.replicas + 1)
                return {"action": "scale_up", "replicas": deployment.replicas,
                        "p95_ms": p95, "reason": "p95 above SLO with queued requests"}
            except ValueError:
                return {"action": "hold", "replicas": deployment.replicas,
                        "p95_ms": p95, "reason": "p95 above SLO but no GPU memory free"}
        if p95 < slo_p95_ms * 0.5 and deployment.replicas > 1:
            self.scale(version, deployment.replicas - 1)
            return {"action": "scale_down", "replicas": deployment.replicas,
                    "p95_ms": p95, "reason": "p95 well under SLO"}
        return {"action": "hold", "replicas": deployment.replicas,
                "p95_ms": p95, "reason": "latency within SLO band"}

    def metrics(self):
        """Serving metrics: counts, TTFT/latency percentiles, throughput,
        and GPU-memory usage."""
        from .eval_pipeline import latency_percentiles

        total_seconds = sum(self.latencies_ms) / 1000.0 if self.latencies_ms else 0.0
        return {
            "requests": self.requests,
            "errors": self.errors,
            "error_rate": round(self.errors / self.requests, 4) if self.requests else 0.0,
            "tokens_generated": self.tokens_generated,
            "tokens_per_second": round(self.tokens_generated / total_seconds, 1) if total_seconds else 0.0,
            "ttft_ms": latency_percentiles(self.ttft_ms),
            "latency_ms": latency_percentiles(self.latencies_ms),
            "requests_by_version": dict(self.requests_by_version),
            "gpu_memory_gb_used": round(self._used_memory_gb(), 2),
            "gpu_memory_gb_free": round(self.free_memory_gb(), 2),
            "deployments": {v: d.to_dict() for v, d in self.deployments.items()},
        }


def tune_batch_size(spec, slo_p95_ms, prompt_tokens=64, completion_tokens=128,
                    max_batch=64):
    """Pick the batch size with the highest throughput whose simulated
    p95 latency stays inside the SLO.

    Latency grows with batch size (decode penalty), so throughput rises
    at first and then the SLO caps it. Returns the best batch size, its
    latency and throughput; if even batch 1 breaches the SLO, batch 1
    is returned with ``within_slo`` False so the caller sees the miss
    instead of getting a silent answer.
    """
    best = None
    for batch in range(1, max_batch + 1):
        _, latency = _latency_ms(spec, prompt_tokens, completion_tokens, batch)
        throughput = batch * completion_tokens / (latency / 1000.0)
        candidate = {"batch_size": batch, "p95_ms": round(latency, 2),
                     "tokens_per_second": round(throughput, 1),
                     "within_slo": latency <= slo_p95_ms}
        if candidate["within_slo"] and (best is None or throughput > best["tokens_per_second"]):
            best = candidate
    if best is None:
        _, latency = _latency_ms(spec, prompt_tokens, completion_tokens, 1)
        return {"batch_size": 1, "p95_ms": round(latency, 2),
                "tokens_per_second": round(completion_tokens / (latency / 1000.0), 1),
                "within_slo": False}
    return best
