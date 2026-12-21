# ML Training & Serving Platform

A small, self-contained platform for training, registering, and serving a
credit-decision model — the kind of infrastructure an ML Training & Serving
team runs: a versioned model registry, an offline training pipeline with a
backfill job, and a serving layer with canary rollout, latency/throughput
tracking, drift checks, and rollback.

**All data in this project is synthetic.** No real customer, credit, or
Affirm data is used anywhere. Features and labels are generated with a
seeded random generator so every run is reproducible.

## What it does

- **Training pipeline** (`ml_platform/training.py`): generates a synthetic
  credit-application dataset (income, debt ratio, credit history length,
  delinquencies, requested amount), trains a logistic-regression model with
  plain-Python gradient descent, and reports accuracy, precision, recall,
  and AUC on a held-out split.
- **Model registry** (`ml_platform/registry.py`): stores versioned models
  with metadata (metrics, training date, feature list, stage) in a JSON
  file, and promotes models through `staging` -> `production` ->
  `archived`. Only one model version is production at a time.
- **Serving API** (`ml_platform/serving.py`): scores applications against
  the production model, with a canary rollout that sends a configurable
  share of traffic to a candidate version, per-request latency tracking,
  and a drift check that compares recent feature distributions with the
  training baseline (population stability index). If drift or error rate
  crosses a threshold, `rollback()` restores the previous production
  version.
- **Offline backfill** (`ml_platform/backfill.py`): re-scores a batch of
  historical applications with a given model version and writes the
  predictions to a CSV, so a new version can be compared with the old one
  before it is promoted.
- **Next-best-action decisioning** (`ml_platform/decisioning.py`): scores
  a small set of candidate actions (care-gap reminder, preventive
  screening nudge, wellness program invite, benefits explanation) for a
  member using the production model, applies simple eligibility and
  business rules (suppress an action already completed, suppress a
  screening nudge when the member was recently screened, cap contacts
  per member per week), picks the best eligible action, and logs each
  decision (timestamp, member, chosen action, scores, model version,
  rules applied) to a JSONL file. An outcome report joins logged
  decisions with supplied outcomes and compares the model-chosen
  decisions against a rule-only baseline (fixed priority order, no
  model scores). This is model-score + business-rule decisioning only —
  it is not reinforcement learning, bandit optimisation, or any other
  adaptive policy. All member data is synthetic, seeded, and
  reproducible; no real member or Humana data is used.
- **Distributed training** (`ml_platform/distributed_training.py`):
  a simulated GPU-cluster training stack — first-fit job scheduler
  with per-tenant GPU quotas (multi-tenant isolation), checkpoint save
  / load with fault recovery (a failed job resumes from its last
  checkpoint), throughput and cost profiling from a parallelism plan,
  LoRA fine-tuning configs (power-of-two rank validation), and
  model/data-parallel planning. All numbers come from the simulated
  hardware model in the module; no real cluster or GPUs are used.
- **Experiment tracking & evaluation harness** (`ml_platform/evaluation.py`):
  logs every training run (hyperparameters, metrics, model version,
  dataset fingerprint) to a JSONL experiment log and picks the best run
  by any metric; evaluates a candidate model version against production
  on the same held-out set and applies a promotion gate (primary-metric
  improvement plus metric floors); and evaluates a keyword ranker for
  the search / knowledge-discovery use case with precision@k and mean
  reciprocal rank over a synthetic docs-and-queries corpus.
- **Hyperparameter tuning** (`ml_platform/tuning.py`) — added
  Nov 30, 2026 for the Point72 ML Infrastructure Engineer role
  (Greenhouse 8945315002): the sweep layer that sits on top of training.
  Search spaces expand deterministically (full grid, or seeded random
  sampling when the grid is too large); successive halving gives every
  trial a small epoch budget first and promotes only the top `1/eta`
  fraction by validation AUC to larger budgets, so weak trials stop
  early instead of burning the full budget. Trials run through the
  platform's own `train` / `evaluate` functions; when a simulated
  cluster scheduler is supplied, each trial is admitted as a job under
  the tenant GPU quota and trials that cannot be admitted are reported
  as `unscheduled`, never silently dropped. Every completed trial is
  logged to the experiment tracker, and the winning model can be
  registered straight into the model registry.
- **LLM serving** (`ml_platform/llm_serving.py`) — added
  Nov 30, 2026 for the Etsy Senior Machine Learning Infrastructure
  Engineer role (ML Enablement): the serving layer for open-source LLMs
  that classic-ML `serving.py` does not cover. An LLM is deployed as a
  weights + KV-cache reservation on GPU memory — weights size from
  parameter count and dtype, KV cache from the transformer shape
  (layers x hidden size) — and deployments are admitted only when they
  fit a fixed GPU-memory budget. Generation is simulated
  deterministically (word-count token estimate, hash-seeded
  pseudo-completions) with a documented latency model: time-to-first-token
  from prefill, decode time growing with batch size and model size.
  Requests route to production or deterministically to a canary version
  by request id; `batch_generate` groups requests up to the max batch
  size; `autoscale` adds or removes replicas on p95 latency against an
  SLO (and holds when no GPU memory is free); `tune_batch_size` picks
  the highest-throughput batch size whose latency stays inside the SLO
  and says so plainly when no batch size can meet it. No real weights
  are loaded and no real GPU is used.
- **Evaluation pipeline** (`ml_platform/eval_pipeline.py`): queues and
  runs evaluation jobs for a model version against a named dataset,
  fingerprints each dataset (content hash) so runs are comparable only on
  the same data, and writes a reproducibility manifest for every run
  (dataset fingerprint + config hash + code version + seed) so a run can
  be re-created exactly. Per-run metrics aggregate accuracy, precision,
  recall, and AUC plus per-row latency percentiles, and a promotion gate
  reuses the evaluation harness to compare a candidate against
  production — refusing to promote when the two runs used different
  datasets.
- **Agentic runtime & model packaging** (`ml_platform/agent_runtime.py`):
  an MCP-style tool registry exposing the platform as named tools
  (`train_model`, `evaluate_candidate`, `package_model`, `explain_model`,
  `drift_check`, plus guarded `promote_model` / `rollback_model` that need
  explicit approval), and an `AgentRuntime` that runs multi-step tasks —
  `validate_and_promote` (train → promotion gate → package → promote) and
  `drift_response` — with a full step trace, idempotency keys, bounded
  retries on transient failures, and a hard stop when the promotion gate
  fails, so a non-improving candidate is never packaged or promoted.
  `package_model` exports a trained model as a portable, checksummed JSON
  manifest (feature schema, weights, framework tag, SHA-256) in the spirit
  of ONNX packaging — a portable envelope, not a real ONNX binary — and
  `load_package` refuses a tampered artifact. `explain_model` ranks
  features by standardised-weight importance (a linear-model ranking, not
  SHAP). Run it with `python3 run_agent_demo.py`.
- **Market-data pipeline** (`ml_platform/market_data_pipeline.py`):
  ingests a stream of synthetic order-book events (adds, cancels, trades),
  featurizes them into price-move signals (log-return, order-flow
  imbalance, realized volatility, relative spread, trade share, cancel
  ratio), and runs a time-ordered train/evaluate cycle for a directional
  model. The split is by time, never shuffled, so a model is always
  tested on events after everything it trained on; labels use prices
  strictly after the feature window, so there is no look-ahead. The
  candidate is gated against a production model trained on order-flow
  imbalance alone, and both are compared with naive baselines (majority
  class, OFI rule) so a win means real signal, not noise. Every run
  writes a reproducibility manifest (dataset fingerprint, config hash,
  code version, seed). Run it with `python3 run_market_data_demo.py`.
  On the default seeded run (20,000 events): candidate AUC 0.8802 vs
  naive OFI-rule AUC 0.8661, accuracy 0.808 vs majority 0.609 — gate
  promotes (AUC delta 0.0141).
- **Payroll exception model** (`ml_platform/payroll_features.py`) —
  added Dec 5, 2026 for the Workday Machine Learning Engineer, Payroll
  role (JR-0108977): the same training / evaluation stack applied to
  synthetic payroll pay-period records. `featurize_payroll_record`
  engineers overtime share, gross-pay variance vs the prior period,
  deduction ratio, and timecard-edit rate from raw pay-period fields
  (zero denominators guarded); `train_payroll_model` fits a logistic
  regression on those features and `flag_exceptions` scores fresh
  records and returns the ones needing administrator review, highest
  score first, with the two features that pushed each record hardest
  toward review. On the default seeded run (2,000 train / 500 test):
  accuracy 0.7060, precision 0.7395, recall 0.9008, AUC 0.7314.
  Run it with `python3 run_payroll_demo.py`.
- **Error analysis & data exploration** (`ml_platform/error_analysis.py`)
  — added Dec 8, 2026 for the Centene Machine Learning Engineer II
  application (req 1679007-2): the JD asks the engineer to analyse model
  errors and design strategies to overcome them, and to explore and
  visualise data to verify data quality. `error_breakdown` buckets
  held-out rows by a feature and reports per-segment error rate with the
  false-positive / false-negative split; `worst_segments` ranks the
  segments failing worse than the model overall; `suggest_strategies`
  maps the error mix to a plain-word fix (threshold or class-weight work
  when real cases are missed, more signal when good cases are flagged,
  more data when a segment is thin); `distribution_summary` prints a
  text histogram of a feature for the data-quality check. On the default
  seeded run (2,000 train / 500 held-out): overall error rate 0.2460,
  worst segment debt_ratio 0.648-0.847 at 0.3387, accuracy 0.7560,
  AUC 0.7474. Run it with
  `python3 run_error_analysis_demo.py`. 9 tests in
  `tests/test_error_analysis.py`.
- **Performance monitoring** (`ml_platform/monitoring.py`): records
  per-request latency and error observations per model version, computes
  rolling p50/p95/p99 latency and error-rate windows over a bounded
  recent window, and checks SLOs (p95 latency threshold, max error rate)
  — every breach is recorded as an alert with the observed value, so an
  operator or an automated rollback can act on it.
- **AI Runtime Services** (`ml_platform/runtime_services.py`) — added
  Nov 30, 2026 for the Visa Associate Data Engineer, AI Studio role
  (REF090692W): the layer that turns the serving platform into an AI
  operating system. A self-service **runtime console** registers model
  and agent deployments and moves them one stage at a time
  (dev -> staging -> production, retire from any stage); a **release
  manager** runs staged canary releases that complete only with explicit
  approval and abort back to the previous version; **governance
  guardrails** run inside the serving path — a grounding check blocks
  agent outputs whose claimed numbers have no cited source (a
  hallucination), a z-score check flags anomalous served values, and a
  PSI drift check flags shifted features — and every decision is written
  to an audit log; a **real-time event stream** with windowed aggregates
  and a **batch feature job** that recomputes the same aggregates from
  the full event log, with `reconcile` comparing the two views so a
  streaming bug shows up as a mismatch instead of shipping wrong
  features. The guardrails are deterministic rule-based checks; a live
  LLM judge plugs into the same interfaces. Demo:
  `python3 run_runtime_services_demo.py` — console promotion, a 20%
  canary release, a guarded serve (gate allowed), a blocked hallucinated
  claim, and a stream/batch reconcile that matches (5 events, mean
  107.0 on both sides).

- **ML platform experience layer** (`ml_platform/platform_experience.py`)
  — added Dec 21, 2026 for the Snap Software Engineer, ML
  Infrastructure, Level 4, ML Platform Experience role (R0047736):
  the developer-experience layer an ML platform team owns. A
  **lineage graph** tracks datasets, feature views, training runs,
  model versions, endpoints, and agents as a DAG (cycles rejected at
  insert): `ancestors` answers what produced a model, `impact`
  answers what a dataset change touches, and a stable fingerprint
  hashes the graph shape. **Feature data-quality gates**
  (`check_feature_batch`) check schema, null rate (NaN counts),
  point-in-time correctness (a feature timestamped after its label
  is leakage and fails the batch), and freshness before a training
  or serving job may consume the data. A **pipeline DAG** runner
  executes steps in dependency order with bounded retries and
  per-step idempotency keys, so a restarted pipeline resumes instead
  of repeating finished work. The **promotion gate**
  (`evaluate_promotion`) promotes a candidate only when its lineage
  is complete (dataset + feature view + training run upstream),
  every data-quality gate passed, and its metric beats production
  by a floor — every refusal names the failed check in plain words.
  Demo: `python3 run_platform_experience_demo.py` — lineage walk,
  four passing gates on 1,000 synthetic rows, pipeline run, and an
  approved promotion (metric 0.812 vs production 0.790). 12 tests in
  `tests/test_platform_experience.py`.

## Layout

```
ml-training-serving-platform/
  README.md
  requirements.txt          # stdlib only; pytest for tests
  run_demo.py               # end-to-end demo: train -> register -> serve -> canary -> rollback
  run_agent_demo.py         # agentic demo: validate -> package -> promote with approval
  run_market_data_demo.py   # market-data demo: ingest -> featurize -> train -> gate
  run_runtime_services_demo.py  # AI Runtime Services demo: console -> release -> guarded serve -> reconcile
  run_payroll_demo.py       # payroll demo: featurize -> train -> evaluate -> flag exceptions
  run_error_analysis_demo.py  # error-analysis demo: breakdown -> worst segments -> strategies -> distribution
  run_platform_experience_demo.py  # platform demo: lineage -> DQ gates -> pipeline -> promotion
  ml_platform/
    __init__.py
    data.py                 # synthetic dataset generation
    training.py             # logistic regression trainer + metrics
    registry.py             # versioned model registry (JSON-backed)
    serving.py              # prediction service, canary, drift, rollback
    backfill.py             # offline batch re-scoring
    decisioning.py          # next-best-action decisioning + outcome tracking
    evaluation.py           # experiment log, promotion gate, retrieval eval (P@k / MRR)
    tuning.py               # grid/random search spaces, successive-halving sweeps, scheduler admission
    llm_serving.py          # open-source LLM serving: GPU-memory admission, batching, canary, autoscale, batch tuning
    eval_pipeline.py        # evaluation job queue, dataset fingerprints, reproducibility manifests
    market_data_pipeline.py # order-book ingestion, featurization, time-ordered train/eval
    monitoring.py           # per-version latency/error tracking, rolling percentiles, SLO alerts
    agent_runtime.py        # MCP-style tool registry, portable model packaging, agent runtime
    runtime_services.py     # runtime console, release manager, serving-path guardrails, real-time + batch
    payroll_features.py     # payroll pay-period featurization, exception model, review flagging
    error_analysis.py       # per-segment error breakdown, worst segments, fix strategies, text histograms
    platform_experience.py  # lineage DAG, feature DQ gates, pipeline DAG, promotion gate
  tests/
    test_data.py
    test_training.py
    test_registry.py
    test_serving.py
    test_backfill.py
    test_decisioning.py
    test_evaluation.py
    test_tuning.py          # search expansion, halving rounds, logging, scheduler quotas, registry hand-off
    test_llm_serving.py     # weights/KV sizing, memory admission, deterministic generation, canary, batching, autoscale, tuning
    test_eval_pipeline.py
    test_market_data_pipeline.py
    test_monitoring.py
    test_agent_runtime.py   # packaging, tool registry, agent tasks, guardrails
    test_distributed_training.py
    test_runtime_services.py  # console, releases, guardrails, stream/batch reconcile
    test_payroll_features.py  # payroll featurization, exception-model training/eval, flagging
    test_error_analysis.py    # error breakdown, worst segments, strategies, distribution summary
    test_platform_experience.py  # lineage, DQ gates, pipeline DAG, promotion gate
```

## Run it

```bash
python3 run_demo.py            # full end-to-end demo (incl. decisioning)
python3 run_agent_demo.py      # agentic demo: validate -> package -> promote
python3 run_market_data_demo.py  # market-data demo: ingest -> featurize -> train -> gate
python3 run_runtime_services_demo.py  # AI Runtime Services demo: console -> release -> guarded serve -> reconcile
python3 run_payroll_demo.py    # payroll demo: featurize -> train -> evaluate -> flag exceptions
python3 run_error_analysis_demo.py  # error analysis: breakdown -> worst segments -> strategies -> distribution
python3 run_platform_experience_demo.py  # platform: lineage -> DQ gates -> pipeline -> promotion
python3 -m pytest -q           # test suite
```

## Design notes

- No external dependencies for the platform itself — the model is plain
  Python so the training, registry, and serving code can be read and run
  anywhere. Only `pytest` is needed for tests.
- The registry is the single source of truth for which version serves
  traffic; the serving layer never hard-codes a version.
- Canary rollout is deterministic per application id (hash-based), so the
  same application always hits the same version during a rollout.
- Drift is checked with PSI on each feature; a feature with PSI above
  0.25 is flagged, and the service exposes it so an operator can decide
  whether to roll back or retrain.

## Ad ML pipeline (added Dec 12, 2026)

- **End-to-end ad ML pipeline** (`ml_platform/ad_ml_pipeline.py`) — added
  Dec 12, 2026 for the Comcast/FreeWheel Machine Learning Engineer 2
  application (R448729): the model as one part of a larger system.
  Ingestion validates synthetic premium-video ad impressions and
  quarantines bad rows with reasons (unknown device, bad hour,
  non-binary label, duplicates) instead of crashing; feature computation
  (device, prime-time, cyclical hour, publisher quality, Bayesian-smoothed
  historical CTR) is shared verbatim between training and serving;
  logistic-regression training reports accuracy, AUC and log-loss on a
  held-out split plus the train-vs-validation AUC gap as an overfitting
  check; the serving wrapper scores impressions with per-request latency
  tracking and profiles p50/p95 latency and throughput, returning error
  payloads instead of raising; monitoring computes PSI drift on feature
  distributions with an alert threshold. Logging and metrics are emitted
  at every stage. On the default seeded run (4,000 impressions):
  validation AUC 0.756, AUC gap -0.008, 500 served requests with
  0 errors, no drift alert. 16 tests in `tests/test_ad_ml_pipeline.py`;
  full suite 187 passing.

- **Platform product analytics** (`ml_platform/product_analytics.py`,
  `run_product_analytics_demo.py`) — added Dec 12, 2026 for the Visa
  Product Analyst, AI/ML Platform role (REF091151W): seeded synthetic
  practitioner-workflow telemetry across seven lifecycle stages (data
  access to monitoring). Ranks workflow friction by median stage minutes
  and repeat-failure rate, baselines time-to-first-run / promotion lead
  time / deployment success / support load before a release and measures
  after (demo: first run 320.6 -> 270.9 median minutes, 15.5% faster),
  gates release readiness on access, reproducibility, governance, evals
  and documented limitations, and scores backlog priorities by friction
  saved per unit effort. All data synthetic.

## Job-matching text model (Dec 13, 2026)

`ml_platform/job_matching.py` adds a marketplace matching model on synthetic
seeded job/resume text pairs: dataset preparation, TF-IDF features (job,
resume, cosine overlap), pure-Python logistic-regression training, AUC /
precision / recall evaluation, F1 threshold tuning, candidate ranking at
inference, and score-drift monitoring with PSI. Held-out run: AUC 0.983,
precision 0.943, recall 0.926, accuracy 0.93, score PSI 0.019. No
Torch/TensorFlow/Hugging Face/XGBoost is used or claimed; the math is
implemented directly. Tests: `tests/test_job_matching.py` (8 tests; 203 in
the full suite).
