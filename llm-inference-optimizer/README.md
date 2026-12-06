# LLM Inference Optimizer

A toolkit for the work an inference-optimization engineer does before an
open model ships on an accelerator: size the model and its KV cache,
quantize the weights and check the accuracy cost, distill a large
teacher into a small student, prune weights with an output-drift gate,
plan tensor-parallel sharding, cost-model kernels with a roofline, and
simulate continuous batching to get latency and throughput numbers.

Built as a portfolio project for an Amazon Software Development Engineer I,
Inference Models Optimization, AWS Neuron Inference application (model
enablement on Trainium: sharding, kernels, accuracy, distributed
inference), and extended Dec 2, 2026 for a Cosmic Labs Member of
Technical Staff, ML Engineer application (production ML systems:
quantization, distillation, pruning, compilation, model serving and
scaling). Extended Dec 6, 2026 for a Zoom AI Engineer, AI Infrastructure
application (inference serving: speculative decoding, reproducible
serving benchmarks). Extended Dec 6, 2026 for a Snap Software
Engineer, ML Infrastructure, Core Inference application (model
export and optimization for recommendation, embedding-generation and
LLM models; canary serving with latency/error gates). All models, hardware profiles, weights, and traffic here are
synthetic and illustrative — no real accelerator specs, no real model
weights, no real customer data. Python standard library only at runtime;
pytest for tests.

## What it does

- **Model sizing** (`inference_optimizer/model.py`) — parameter counts,
  weight memory, FLOPs per token, and KV-cache size from a model shape.
  Presets: `tiny-0.5b`, `small-2b`, `glm-4b`, `kimi-8b` (open model
  families an enablement team works with).
- **Quantization** (`inference_optimizer/quantization.py`) — symmetric
  per-tensor and per-row INT8 quantization with dequantization, max
  absolute error, cosine similarity, and an accuracy-parity check against
  a tolerance: the gate that decides whether a model may serve in INT8.
- **Distillation** (`inference_optimizer/distillation.py`) — knowledge
  distillation, added Dec 2, 2026 for the Cosmic Labs ML Engineer role:
  temperature-scaled softmax, Hinton KD loss (soft teacher targets plus
  hard labels, with the T² factor), and a linear student trained by
  gradient descent on a seeded synthetic dataset. The student init uses
  a different random stream than the teacher, so the student starts
  ignorant and has to learn: loss 0.399 → 0.184, teacher agreement
  0.75 → 1.00 over 200 epochs. No real teacher model or training data.
- **Pruning** (`inference_optimizer/pruning.py`) — magnitude pruning,
  added Dec 2, 2026 for the Cosmic Labs ML Engineer role: unstructured
  per-weight and per-row pruning to a target sparsity, structured
  row/filter pruning by L2 norm (the surviving matrix stays dense, so
  it runs at full speed), and a prune gate that measures output drift
  on sample inputs and rejects the prune when drift exceeds tolerance.
  Demo: 50% sparsity, drift 2.500, gate passes at tolerance 3.0.
- **Sharding** (`inference_optimizer/sharding.py`) — tensor-parallel
  plans: attention heads and MLP slices split evenly across devices,
  with the all-reduce traffic per token that limits how far sharding
  scales. Uneven splits are rejected, not silently unbalanced.
- **Kernels** (`inference_optimizer/kernels.py`) — a naive matmul and a
  cache-blocked (tiled) matmul that must agree, a scaled dot-product
  attention-score reference, and a roofline model that says whether a
  kernel is compute-bound or memory-bound.
- **Continuous batching** (`inference_optimizer/batching.py`) — a
  deterministic step simulator: prefill batched up to a token budget,
  one decode token per active request per step, KV-cache blocks reserved
  per request. Reports time-to-first-token, total steps, and throughput.
- **Speculative decoding** (`inference_optimizer/speculative.py`) —
  added Dec 6, 2026 for the Zoom AI Engineer role: a seeded simulator
  where a small draft model proposes up to k tokens and the target model
  verifies them in one forward pass, plus one bonus token per step. The
  measured tokens per target pass is checked against the closed-form
  expectation (1 - p**(k+1)) / (1 - p); a `compare_lookaheads` helper
  ranks lookaheads by speedup, and an `acceptance_gate` ships a config
  only when its measured speedup clears a threshold. Seeded run at
  k=4, p=0.80, 20,000 tokens: 3.36 tokens per target pass, matching the
  closed form 3.3616.
- **Serving benchmark** (`run_benchmark.py`) — added Dec 6, 2026 for the
  Zoom AI Engineer role: one fixed workload (small-2b on accel-80gb,
  batch 16, seq 2048, seed 7) run through baseline FP16, INT8,
  speculative, and speculative+INT8, printed as a reproducible table so
  an optimisation is only claimed when the numbers move. Seeded run:
  baseline 2,711.9 tokens/sec, INT8 5,423.9, speculative 8,975.5,
  speculative+INT8 17,951.4 — speculative+INT8 is 6.62x baseline.
- **Profiler** (`inference_optimizer/profiler.py`) — end-to-end: weight
  + KV memory, does the model fit, roofline latency per decode step, and
  throughput; `compare_configs` ranks dtype / tensor-parallel choices.
- **CLI** (`inference_optimizer/cli.py`) — `optimize` compares configs
  for a model/hardware pair; `demo` runs a small end-to-end pass.
- **Serving monitor** (`inference_optimizer/serving_monitor.py`) —
  the post-deployment half: latency SLO checks (p50/p95/p99, tail-stall
  vs systematic bottleneck call), research-vs-production output
  comparison with a tolerance gate, discrepancy triage that ranks
  likely causes (quantization drift, preprocessing mismatch, batching
  nondeterminism, kernel change) with the check that would confirm
  each, and a serving-health snapshot (GPU memory pressure,
  utilisation, error rate, SLO state).
- **Model export** (`inference_optimizer/export.py`) — added Dec 6,
  2026 for the Snap ML Infrastructure, Core Inference role: prepare
  a recommendation model (two-tower: user tower + item tower over
  fp32 embedding tables), an embedding-generation model (transformer
  backbone + mean/cls/last pooling), or an LLM for production use.
  `plan_export` picks a dtype and runtime and runs four gates
  (supported dtype, supported runtime, fits serving hardware, under
  the artifact size budget) and records an artifact manifest with a
  checksum; `optimize_for_serving` gives the quantization size and
  memory-traffic speedup for a dtype (the INT8 accuracy gate still
  decides whether the model may serve in INT8).
- **Canary serving** (`inference_optimizer/canary_serving.py`) —
  added Dec 6, 2026 for the Snap ML Infrastructure, Core Inference
  role: staged rollout of a new inference component, 5% → 25% →
  100%, each advance gated on the latency SLO and an error-rate
  budget, with rollback to the stable version. Routing is
  deterministic (SHA-256 of the request id), so the same request
  always lands on the same version; `compare_versions` ships a
  candidate only when its p95 is inside the SLO and at least as
  fast as the stable version.
- **Core Inference benchmark** (`run_core_inference_benchmark.py`)
  — added Dec 6, 2026 for the Snap ML Infrastructure, Core
  Inference role: one fixed workload per model kind on the
  accel-80gb profile — recommendation scoring (fp32 vs fp16 export),
  embedding generation (fp16 vs INT8 export), LLM decode (fp16 vs
  INT8) — plus a canary-rollout demo that advances rec-small v2
  from 5% to 100% and counts how sampled requests route. Seeded
  run: recommendation fp32 10,146,104 candidates/sec, fp16
  20,239,637; embedding fp16 7,316 items/sec, INT8 8,573; LLM fp16
  1,568.1 tokens/sec, INT8 3,136.1; canary advanced 5% → 25% → 100%,
  1000/1000 sampled requests route to the candidate at 100%.

## Why it is new — distinctness check

Checked against the closest projects already in
`dharmaeswar/personal_projects` before building:

- `ml-training-serving-platform` trains a small classifier, keeps a
  model registry, and serves it with canary rollout and drift checks.
  It serves one finished model; it never sizes, shards, quantizes, or
  profiles inference, and has no batching scheduler or kernel model.
- `model-api-gateway` is the API layer in front of hosted endpoints
  (auth, rate limiting, routing, metering, billing). It never touches
  weights, kernels, KV cache, or batching.
- `llm-rollout-toolkit` is an LLM sampling / rollout-loop library
  (chat templates, tokenizers, tool calls, graders). It runs prompts
  through a model; it never optimizes how the model itself executes.
- `llm-training-data-infrastructure` is data plumbing for training
  (catalog, ingestion, quality gates, lineage). It never serves a model.

Different idea and problem statement from every project in the repo:
making LLM inference itself faster and cheaper on an accelerator —
sharding, quantization with an accuracy gate, kernel cost models, and
continuous batching — not training, serving APIs, rollout loops, or
training data.

## Run it

```bash
python3 -m pytest tests/ -q
python3 run_demo.py
python3 run_serving_monitor.py
python3 run_core_inference_benchmark.py
python3 -m inference_optimizer.cli optimize --model glm-4b --hardware accel-80gb --batch 8 --seq 2048
```

## Demo output

```text
Model glm-4b: 4.16B params, 7.76 GiB in fp16, 360 KiB of KV cache per token
INT8 round trip: max error 0.0043 (scale 0.0182)
Tensor-parallel TP=2: 16 heads per device, 2.08B params per device, 360 KiB all-reduce per token
4096^3 matmul roofline on accel-80gb: 0.46 ms (intensity 1365 FLOP/byte)
Best config on accel-80gb: 1-byte weights, TP=2, 3134.3 tok/s, bound by memory
Continuous batching: 128 steps, 7.5 tokens/step, max 2 requests active at once
Distillation: student loss 0.399 -> 0.184, teacher agreement 0.75 -> 1.00 over 200 epochs (T=4.0, alpha=0.7)
Pruning: 50% sparsity, output drift 2.500, gate passes at tolerance 3.0
Magnitude prune demo: kept mask [0, 1, 0, 1, 0, 1] (smallest-magnitude weights removed)
```

## Tests

- **144 pytest tests, all passing** (`python3 -m pytest tests/ -q` from
  the project directory): model shapes (12), quantization (11),
  sharding (7), kernels (13), batching (9), profiler (9),
  serving monitor (16), distillation (15), pruning (13),
  speculative decoding (12), export (14), canary serving (13).
