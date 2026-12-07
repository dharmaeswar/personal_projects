# LLM Training Data Infrastructure

A Python service for the data infrastructure behind LLM training: a
dataset catalog, batch and streaming ingestion with content-hash
deduplication, quality gates with quarantine, lineage tracking, and
dashboards for catalog health, ingestion throughput and pipeline health.

Built as a portfolio project for a Software Engineer, Data
Infrastructure application (distributed training pipelines, multimodal
data catalogs, intelligent processing over large corpora). All datasets,
records and owners are synthetic demo data; nothing here describes a
real platform or real training data. Python standard library only — no
third-party runtime dependencies.

## What it does

- **Catalog** (`llm_data_infra/store.py`) — register datasets by
  modality (text, image, audio, multimodal) with immutable versions;
  search the catalog by name or description.
- **Ingestion** (`llm_data_infra/ingestion.py`) — batch ingest and a
  streaming consumer loop with the same gates: SHA-256 content-hash
  dedup per dataset version, quality gates, quarantine instead of
  silent drops, and a per-run job record with counts.
- **Quality gates** (`llm_data_infra/quality.py`) — completeness,
  text-length bounds, allowed modality, and a PII-pattern scan (email /
  SSN-like strings) that quarantines the record with the failure reason.
- **Lineage** — provenance edges from parent dataset version to child
  (e.g. `dedup+filter`, `caption-join`) so any derived dataset can be
  traced back to its sources; every state change is audit-logged.
- **Dashboards** (`llm_data_infra/service.py`) — per-dataset stats
  (records, accepted, quarantined, dedup rate, quality failures,
  lineage edges) and an ingestion summary with accept rate and
  pipeline health.
- **HTTP API** (`llm_data_infra/server.py`) — stdlib `http.server`
  JSON API plus a dashboard page; no framework needed.
- **Parallel sharded loading** (`llm_data_infra/loader.py`) — records
  are assigned to shards deterministically by content hash; quality-gate
  evaluation runs in parallel across shards on a worker pool, then a
  single-threaded commit phase inserts them (one writer avoids
  database-lock contention, and content-hash dedup makes re-ingest
  idempotent). Each shard reports its own counts.
- **Checkpoint / resume** (`llm_data_infra/checkpoint.py`) — a small
  JSON checkpoint is written after every shard commits. If the process
  dies mid-run, the next run loads only the shards not yet checkpointed
  as done, so no shard is loaded twice and no record is inserted twice.
- **Storage tiering** (`llm_data_infra/tiering.py`) — places datasets,
  checkpoints, scratch data and snapshots across four tiers (node-local
  NVMe, shared parallel file system, S3-compatible object storage,
  archive) by access temperature and size; the latest checkpoint always
  stays hot, older checkpoints tier down, and `plan_moves` lists the
  moves that bring misplaced objects onto their ideal tier.
- **Quotas, capacity and lifecycle** (`llm_data_infra/quotas.py`) —
  per-team byte quotas with attribution and refusal of over-quota
  writes, stale-data cleanup planning by retention window, and a
  capacity forecast (days until the pool is full at current growth).
- **I/O telemetry** (`llm_data_infra/telemetry.py`) — records reads,
  writes and checkpoint save/restore events, splits data into hot and
  cold, flags stalls (latency far above the tier expectation), measures
  metadata pressure per tier, and suggests placement fixes.
- **Informativeness curation** (`llm_data_infra/curation.py`) — scores
  each candidate record for how much new signal it would add to training
  (0.7 word-trigram novelty against records already selected plus 0.3
  text-length fit), then greedily assembles a training-ready split under
  a record budget and minimum score. Exact duplicates drop by content
  hash; near-duplicates of a kept record score low because their
  trigrams are already seen. Deterministic: the same corpus always
  curates to the same split.

## Run it

```bash
python -m llm_data_infra     # serves http://127.0.0.1:8000
python run_demo.py            # seeds synthetic data, prints the summary
python run_training_loader.py # parallel sharded load, crash, resume; writes training_loader_report.json
python run_tiering_demo.py    # tiering, quotas, telemetry; writes tiering_demo_report.json
python run_curation_demo.py   # informativeness curation; writes curation_demo_report.json
python -m pytest tests/ -q    # 59 tests
```

Tiering demo (`run_tiering_demo.py`): 8 synthetic objects across 3
teams — 7 placement moves planned (hot dataset and latest checkpoint up
to NVMe, cold data down to object storage, snapshots to archive),
940 GiB of stale data flagged for cleanup, 3 I/O stalls found, and the
shared file system flagged for metadata pressure.

Example API flow:

```bash
curl -X POST localhost:8000/api/datasets \
  -d '{"name":"webtext-v3","modality":"text","owner":"data-platform"}'
curl -X POST localhost:8000/api/datasets/1/versions -d '{"version":"3.0"}'
curl -X POST localhost:8000/api/ingest/batch \
  -d '{"dataset_id":1,"version":"3.0","modality":"text","records":[{"text":"..."}]}'
curl localhost:8000/api/dashboard
```

Demo seed: 2 datasets, 7 records ingested — 4 accepted, 1 duplicate
dropped by content hash, 2 quarantined (too short, PII pattern);
accept rate 0.57 on the deliberately dirty demo feed.

Training-loader demo (`run_training_loader.py`): 220-record synthetic
corpus, 4 shards, crash simulated after 2 shards, resume from
checkpoint — crash + resume totals equal a clean single-pass load
exactly (200 accepted, 10 duplicates, 10 quarantined), with no record
stored twice. See `training_loader_report.json`.

Curation demo (`run_curation_demo.py`): 12-record synthetic corpus —
6 kept under a budget of 6 at minimum score 0.25, 1 exact duplicate
dropped, 1 empty record dropped, 2 near-duplicates and 1 fresh record
left over budget. See `curation_demo_report.json`.

## Honest limits

- The loader is a CPU-bound, in-process pipeline on SQLite: gate
  evaluation runs in parallel, but the commit phase is single-threaded
  by design. It models sharding, parallelism and fault-tolerant resume
  for training-data loading; it is not a distributed system and claims
  no GPU, CUDA/Triton kernel, or multi-node training work.
- Tiering, quotas and telemetry are the same kind of model: they
  implement the placement, accounting and stall-detection logic on
  synthetic objects in-process. They are not a real distributed file
  system, object store, Kubernetes operator or Slurm integration, and
  claim no production multi-cloud deployment.

## Added Dec 7, 2026 — Model lifecycle: ML platform tooling for data-science teams (Chewy SWE II, Data Science & AI)

New module `llm_data_infra/model_lifecycle.py` + runner `run_lifecycle_demo.py` + 18 tests in
`tests/test_model_lifecycle.py`, for the platform work behind Chewy's Data Science & AI
capabilities (develop, evaluate, and deploy ML and generative-AI solutions at scale):

- **Experiment tracking** — `log_experiment` / `best_run` record runs with params and
  metrics and pick the best run on any metric.
- **Model registry** — `register_model` versions models with metrics and artifacts;
  duplicate versions are rejected.
- **Champion/challenger promotion** — `promote_challenger` promotes only when the
  challenger beats the champion on the primary metric by at least 0.01 AND its eval
  gate passed.
- **Evaluation harness** — `evaluate_model` scores a model version over a seeded 60-item
  eval set (accuracy + latency p95) with a pass/fail gate (accuracy >= 0.80, p95 <= 100ms).
- **Drift monitoring** — `drift_score` is a PSI-style binned score: <0.1 stable, 0.1–0.25
  watch, >0.25 drift. The shifted seeded sample scores 4.419 (drift); an identical
  sample scores 0.0 (stable).
- **Serving readiness** — `serving_readiness` is a deploy/no-deploy decision over the eval
  gate, drift verdict, and latency budget; any failed gate blocks the deploy.
- **Staged rollout** — `rollout` plans 5% → 25% → 100% stages and rolls back at the stage
  where the metric regresses.

### Lifecycle results (real run, Dec 7, 2026)

```
experiments_logged=2 best_run_accuracy=0.85 models_registered=2
promotion: v2 promoted over v1 (gain 0.0400 on accuracy)
eval: champion 0.70, challenger 1.00, challenger p95 52ms, gate passed
drift: shifted 4.419 (drift), identical 0.0 (stable); serving_ready=true
rollout: 5 -> 25 -> 100; regression at 25% rolls back
```

- Full suite: `python -m pytest tests/ -q` — **59 passed** (41 existing + 18 new
  in `tests/test_model_lifecycle.py`).

### How to run the lifecycle demo

```bash
python run_lifecycle_demo.py
python -m pytest tests/test_model_lifecycle.py -q
```

Honest limits: runs locally on the standard library over seeded demo data; no real model
is trained and no real service is deployed — the project demonstrates the experiment,
registry, evaluation, drift and rollout patterns an ML platform needs, and the resume
does NOT claim MLflow, Airflow, Kubeflow, SageMaker, Kubernetes, or production model
serving.
