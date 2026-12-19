# GPU Inference Platform

A Python model of the core platform systems behind an AI inference
service like Replicate: accept inference requests, queue them fairly
across tenants, schedule them onto GPU nodes across multi-cloud
Kubernetes clusters, estimate and reduce cold starts, meter usage for
billing, and migrate live traffic to a new platform (Workers AI) with
dual routing, shadowing, and graceful fallback.

Built as a portfolio project for a Senior Platform Engineer, Replicate
application at Cloudflare (Greenhouse 8406944). All clusters, models,
traffic, and prices here are synthetic and illustrative — no real
Cloudflare systems, traffic, customers, or data. Python standard
library only at runtime; pytest for tests.

Skills used: only skills Dharma has verified — Python, PyTest,
Kubernetes and EKS concepts, AWS, Terraform, Jenkins, Git, Linux,
Bash. Go, TypeScript, Triton/vLLM/Cog, and Cloudflare Workers /
Workers AI are JD-core skills Dharma does **not** yet have at
production level — they are flagged as gaps in the application
package, not claimed here.

## What it does

- **Request queue** (`inference_platform/queue.py`) — per-tenant fair
  queue: requests are served in priority order, one per tenant in turn
  (round robin), so a single tenant flooding the queue cannot starve
  the rest. Requests past their deadline are dropped, not served late.
- **Cluster inventory** (`inference_platform/clusters.py`) — GPU nodes
  grouped into clusters, one Kubernetes cluster per cloud provider
  (AWS, GCP, or bare metal). Tracks GPU type, count, memory, and which
  models are already loaded on each node.
- **GPU-aware scheduler** (`inference_platform/scheduler.py`) — places
  a request on a warm node first (model already loaded, no extra GPU
  memory), otherwise on the least-utilized node that fits the model,
  preferring the caller's provider. A request that fits nowhere stays
  queued, never forced onto a node that cannot hold it.
- **Cold-start model** (`inference_platform/coldstart.py`) — tracks
  which models are warm on which nodes, estimates cold-start latency
  from cached image layers and weight-load time, and picks prewarm
  candidates from recent demand so the next request for a hot model
  lands warm.
- **Usage metering and billing** (`inference_platform/metering.py`) —
  every completed request is metered in GPU-seconds and tokens, summed
  per tenant and per model, and priced into billing lines. Metering is
  kept separate from scheduling so billing reflects exactly what ran,
  even when a migration changes where it ran.
- **Dual-routing migration** (`inference_platform/migration.py`) —
  splits live traffic between the legacy platform and Workers AI, with
  a shadow fraction sent to the new platform and compared without
  serving its answer. On a new-platform error the router falls back to
  legacy so the customer never sees the failure. A compatibility
  adapter translates the legacy request shape into the new platform's
  shape, so existing customers need no change.
- **Observability** (`inference_platform/observability.py`) —
  counters, latency percentiles (nearest-rank), and a structured event
  log, so on-call can see queue depth, cold starts, fallbacks, and slow
  paths without guessing.

## Why it is new — distinctness check

Checked against the closest projects already in
`dharmaeswar/personal_projects` before building:

- `llm-inference-optimizer` makes inference itself faster on one
  accelerator (quantization, sharding, kernel cost models, continuous
  batching). It never accepts requests from tenants, never schedules
  across clusters, never queues, and never meters usage.
- `model-api-gateway` is the API layer in front of hosted endpoints
  (auth, rate limiting, routing, metering, billing). It never
  schedules work onto GPU nodes, never handles cold starts or model
  caching, and never migrates traffic between platforms.
- `gpu-cluster-node-readiness` checks whether GPU nodes are ready to
  serve. It never queues or schedules requests, never meters usage,
  and never routes traffic.
- `serverless-control-plane` manages the lifecycle of serverless
  projects across clouds (provision, reconcile, autoscale, triage).
  It never serves inference requests, never schedules GPU work, and
  never handles model cold starts or inference metering.
- `ml-training-serving-platform` trains a classifier and serves it
  with canary rollout and drift checks. It serves one finished model
  and never schedules across a GPU fleet or migrates traffic.

Different idea and problem statement from every project in the repo:
operating the inference platform itself — accepting, queueing,
GPU-scheduling, cold-starting, metering, and migrating inference
requests across multi-cloud Kubernetes clusters — not optimizing one
model's execution, not the API layer, not node readiness, and not
serverless project lifecycle.

## Run it

```bash
python -m pytest tests/ -q   # 49 tests
python run_demo.py            # end-to-end demo, no network
```

The demo builds two clusters (AWS us-east-1, GCP europe-west1) with
GPU nodes, queues four requests from two tenants, schedules them with
a warm model, estimates cold starts, meters usage, and shadows 25% of
traffic to Workers AI, then prints a prewarm plan, billing lines, and
metrics.

## Honest limits

Single-process, in-memory model: no real Kubernetes API, no real GPU
or container runtime, no real network, no persistent state. The
scheduler models capacity and warmth only — no bin-packing across
fractional GPUs, no preemption, no autoscaling. Cold-start times are
estimates from configured sizes and rates, not measured pulls. Prices
are illustrative rates, not Cloudflare pricing. The migration router
models routing decisions; it does not move real traffic.

## Clockwork DevOps update (Dec 19, 2026)

- **Fabric health** (`inference_platform/fabric_health.py`) — synthetic GPU-link samples classified for congestion, error rate, and latency; pacing rate that backs off as utilization rises; fabric summary/alerts; reroute candidates preferring idle healthy links. 8 new tests. Synthetic data only; no real Clockwork fabric or cluster claimed.
