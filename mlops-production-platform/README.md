# MLOps Production Platform

An end-to-end MLOps platform for a production ML team — the infrastructure
that sits between a trained model and the users who depend on it: experiment
tracking, a versioned model registry with a promotion gate, CI/CD for ML
with rollback, containerized serving on Kubernetes, Terraform AWS
infrastructure, monitoring with SLOs, and a GenAI/AgentOps layer (LLM
evaluation, tracing, guardrails, cost tracking).

Built as a portfolio project for the Unum Senior MLOps Engineer
application (req 836516). Extended Dec 5, 2026 for the Target Senior AI
Engineer – Advanced AI application (R0000478792) with a prompt
orchestration, RAG retrieval and model-API layer. All data is synthetic and seeded; no real
customer, model, or company data is used, and nothing here touches a real
cloud account, cluster, or model host.

## The problem

A model that scores well offline can still fail in production: an
untracked experiment cannot be reproduced, a regressing version gets
promoted by hand, a deploy with no rollback leaves a bad model serving
traffic, drift goes unnoticed until users complain, and an LLM agent
hallucinates a figure, leaks PII, or burns through its token budget with
no one watching. This platform closes each of those gaps with a named
check at every step.

## What it does

- **MCP tool server** (`mlops/mcp_tools.py`) — the platform as LLM-callable
  tools (Model Context Protocol style): `list_models`, `predict`,
  `drift_report`, `deployment_health`, `generate_sql` (template-based,
  allowlisted SELECTs only, with prompt-injection and destructive-SQL
  screens — the automated-SQL-generation agentic workflow), and
  `promote_model`, which needs a server token plus `confirm=true` and
  still goes through the registry's promotion gate. JSON-schema argument
  validation, MCP-shaped `tools/list` / `tools/call` responses, and an
  audit log of every call.
- **Experiment tracking** (`mlops/tracking.py`) — MLflow-style run log:
  parameters, metrics, dataset fingerprint and code version per run;
  best-run selection; cross-run comparison that refuses to compare runs
  trained on different datasets.
- **Model registry** (`mlops/registry.py`) — versioned registry with
  staging → production → archived stages; promotion requires the
  candidate to beat production on a chosen metric plus metric floors;
  rollback restores the last archived version.
- **Serving** (`mlops/serving.py`) — hash-based canary routing (the same
  request id always hits the same version), per-request latency tracking,
  PSI drift checks against the training baseline, error-rate checks, and
  rollback when drift or errors cross a threshold.
- **CI/CD** (`mlops/cicd.py` + `.github/workflows/mlops-ci.yml`) — ordered
  test → build → scan → deploy stages that stop on the first failed
  check and roll back a failed deploy; the workflow file is validated
  in code for the required jobs, pytest step, Docker build and rollback.
- **Pipeline templates** (`mlops/pipeline_templates.py`) — one
  `TemplateSpec` renders the same four-stage CI/CD pipeline (test →
  build → scan → deploy) for GitHub Actions, Jenkins, or Azure DevOps,
  plus the Helm chart and the Argo CD Application (automated sync,
  prune, self-heal) that carry the image to Kubernetes; a scan gate
  blocks deploys on critical findings or more than 5 high findings,
  and `validate_template` refuses a pipeline missing a stage, the
  pytest step, the Docker build, or a Helm/Argo CD deploy step.
- **Infrastructure as code** (`mlops/infra.py`, `terraform/`, `k8s/`) —
  Terraform for AWS (versioned S3 artifact store, Aurora MLflow
  database, EKS cluster, ECR registry) and Kubernetes Deployment/Service
  manifests (3 replicas, CPU/memory limits, readiness + liveness
  probes, pinned image tag); validators check both without a live
  cloud account or cluster.
- **Monitoring** (`mlops/monitoring.py`) — rolling p50/p95/p99 latency
  and error rates per version, SLO checks with named breaches, and
  Prometheus-format metric export.
- **Tuning** (`mlops/tuning.py`) — feature engineering for feed/ranking
  events (ratios, recency decay, log transforms), gradient-boosted trees
  (XGBoost-style, written from scratch in pure Python), k-fold
  cross-validation, grid search over hyperparameters, and a holdout-gated
  model selection that rejects a CV winner whose holdout AUC misses the
  floor or gaps too far from CV (overfit).
- **Fine-tuning evaluation** (`mlops/finetune.py`) — an LLM fine-tuning
  loop that scores base vs fine-tuned answers on the same fixed eval set
  (groundedness + required-fact completeness) and ships only when the
  fine-tuned model improves the pass rate with zero regressions; the
  models are deterministic stand-ins, no API calls.
- **AgentOps** (`mlops/agentops.py`) — groundedness evaluation for RAG
  answers (every claimed number must appear in the cited context), PII
  and prompt-injection guardrails, span tracing for agent runs, and
  per-call token cost tracking against a budget.
- **Prompt orchestration & RAG** (`mlops/prompt_orchestration.py`) —
  versioned prompt templates, keyword retrieval over a document store,
  token-budget context packing that names dropped docs, a model-API
  client with retries and a fallback backend, and a one-call RAG answer
  run that is traced, costed, guardrail-screened and gated on
  groundedness; the model is a deterministic stub, no API calls.

## Update — Dec 9, 2026 (Paramount Senior ML Platform Engineer, 1383757900)

The MCP tool-server module above was added for this role: the posting
asks for an ML Ops platform plus an Agentic AI layer — self-serve,
LLM-callable tools (Model Context Protocol), automated SQL generation,
variance diagnostics and model post-mortems for stakeholders. The new
`mlops/mcp_tools.py` exposes the registry, serving layer, monitor and a
guarded SQL generator as six MCP-style tools (`list_models`, `predict`,
`drift_report`, `deployment_health`, `generate_sql`, `promote_model`),
with JSON-schema argument validation, an audit log, prompt-injection
and destructive-SQL screens on the SQL tool, and a server-token plus
explicit-confirm requirement on the one mutating tool — which still goes
through the registry's promotion gate. Test suite now 107 tests passing.

## Update — Dec 8, 2026 (Humana Senior DevOps Engineer, R-430617)

The pipeline-templates module above was added for this role: the
posting asks for standardized CI/CD pipeline templates for AI/ML
implementations, GitHub/Jenkins/Azure DevOps pipelines, Docker,
Kubernetes, Helm, Argo CD and pipeline-as-code, plus a security gate
on the delivery path. The demo now renders a GitHub Actions workflow
from one spec, validates it, renders the Helm chart and Argo CD
Application, and runs the scan gate — with 95 pytest tests passing.

## Update — Dec 5, 2026 (Target Senior AI Engineer – Advanced AI, R0000478792)

The prompt orchestration and RAG module above was added for this role:
the posting asks for LLM-powered applications, model APIs, prompt
orchestration, retrieval-augmented generation, evaluation approaches,
observability, containers and production deployment. The demo now runs a
full RAG answer (retrieve → pack → render → screen → model call →
groundedness gate, PASS) alongside the existing path, with 80 pytest
tests passing.

## Update — Dec 3, 2026 (Reddit Machine Learning Engineer, req 1016.35.5)

The tuning and fine-tuning-evaluation modules above were added for this
role: the posting asks for feature engineering, model selection and
hyperparameter tuning, XGBoost training and serving, large-scale ML
systems, and fine-tuning and evaluating LLM models. The demo now runs
the full path — tune a boosted-trees ranker on synthetic feed events
(best config CV AUC 0.9957, holdout AUC 1.0, promoted) and evaluate a
LoRA-style fine-tune (pass rate 0.75 → 1.0, one fix, no regressions,
SHIP) — with 67 pytest tests passing.

## Run it

```bash
python3 run_demo.py            # end-to-end demo: track -> register -> gate -> serve -> monitor -> AgentOps
python3 -m pytest -q           # test suite
```

The demo trains a small logistic model on 400 seeded synthetic rows
(accuracy 0.9925), promotes it through the gate, serves 50 requests with
a 20% canary, runs the CI/CD pipeline (which now runs the real pytest
suite instead of a hardcoded count), validates the Terraform and
Kubernetes definitions, and finishes with tuning (boosted-trees ranker,
CV AUC 0.9957, holdout AUC 1.0), a fine-tuning evaluation (pass rate
0.75 → 1.0, SHIP), an LLM groundedness check, guardrail screens and a
cost summary, plus a RAG orchestration run (retrieve → pack → render →
screen → model call → groundedness gate, PASS).

## Layout

```
mlops-production-platform/
  README.md
  requirements.txt          # pytest only; the platform itself is stdlib
  run_demo.py               # end-to-end demo
  Dockerfile                # pinned-tag serving image
  .github/workflows/mlops-ci.yml   # test -> build -> scan -> deploy + rollback
  k8s/deployment.yaml       # 3 replicas, limits, readiness/liveness probes
  k8s/service.yaml          # ClusterIP service
  terraform/main.tf         # S3 artifacts, Aurora MLflow DB, EKS, ECR
  terraform/variables.tf
  mlops/
    __init__.py
    tracking.py             # experiment tracking, dataset fingerprints
    registry.py             # versioned registry, promotion gate, rollback
    serving.py              # canary routing, drift PSI, rollback
    cicd.py                 # pipeline stages, workflow validation
    pipeline_templates.py   # standardized CI/CD templates, Helm, Argo CD
    infra.py                # Terraform + Kubernetes validators
    monitoring.py           # latency/error stats, SLOs, Prometheus export
    tuning.py               # features, boosted trees, CV, search, selection
    finetune.py             # LLM fine-tune eval loop, ship/hold verdict
    agentops.py             # RAG groundedness, guardrails, tracing, cost
    prompt_orchestration.py # prompt templates, RAG retrieval, model API
    mcp_tools.py            # MCP tool server: platform as LLM-callable tools
  tests/
    test_tracking.py
    test_registry.py
    test_serving.py
    test_cicd.py
    test_infra.py
    test_monitoring.py
    test_tuning.py
    test_finetune.py
    test_agentops.py
    test_prompt_orchestration.py
    test_mcp_tools.py
```

## Honest limits

Synthetic data only; the model is a plain-Python logistic regression, not
a production model. The serving layer, CI/CD pipeline and IaC validators
are modelled in-process — there is no live AWS account, Kubernetes
cluster, MLflow server, or LLM behind them, and the project claims no
production traffic, real deployments, or anything about any real
company's systems. The project demonstrates MLOps platform work for
this role; it is NOT claimed as job experience on the resume.

## Update — Dec 12, 2026 (Twilio Machine Learning Engineer L2, GH 8476922)

Added `mlops/evals.py`: an offline + online evaluation gate for ML/LLM
workloads. Offline eval scores a versioned case set (SHA-256 dataset
fingerprint ties the result to an exact dataset version); online eval
summarises error rate, p95 latency and mean cost per request; the
promotion gate promotes only when accuracy, error rate, p95 latency and
cost all pass, naming every failing reason. 6 new tests in
`tests/test_evals.py`; full suite 113 passing.

## Update — Dec 14, 2026 (New York Life Senior Associate, MLOps Engineer, Req 95514)

Added `mlops/onboarding.py`: configuration-driven model onboarding for a
managed inference platform (Amazon SageMaker in that posting), modelled
locally with no AWS calls. One declarative `OnboardingSpec` carries the
runtime, artifact URI, input/output field schema, batch schedule or
real-time instance type, AUC readiness floor, null-rate data-quality
ceiling and named owner; `validate_spec` and `readiness_verdict` name
every problem instead of failing silently, and `check_batch` gates an
inference batch on missing fields, types, ranges and null rate before
scoring. `r_to_python_parity` proves a modernized Python workflow
reproduces the R workflow it replaces (row-aligned scores, tolerance,
mismatch rate; NaN never counts as agreement) before cutover. 11 new
tests in `tests/test_onboarding.py`; full suite 124 passing. The demo
now ends with an onboarding-readiness verdict and an R-to-Python parity
check. Honest limit unchanged: this validates SageMaker-style specs
in-process; it is not a live SageMaker deployment and claims no
production SageMaker experience.

## Update — Dec 15, 2026 (Reddit Machine Learning Platform Engineer, GH 8486997)

Added `mlops/prediction_logging.py`: an in-process model of ML Data
Platform / ML Indexing work. `SignalRegistry` governs signals before use
(owner, purpose, PII flag with a 30-day retention ceiling, duplicate
rejection); `PredictionLog` appends predictions only for registered
signals, rejects duplicate request ids and out-of-range scores, accepts
batch logs, and joins delayed labels into training rows;
`InvertedIndex` indexes documents by token and returns top-k candidates
by token overlap for low-latency retrieval, with re-indexing replacing
old postings. 8 new tests in `tests/test_prediction_logging.py`; full
suite 132 passing. Honest limit: synthetic data only, modelled locally —
no Spark, Iceberg, Kubernetes control plane or live Reddit system runs,
and no production ML-platform experience is claimed from this project.
## Update — Dec 22, 2026 (T-Mobile Software Engineer, AI/ML Platform Engineering, REQ381762)

Added `mlops/telemetry_triage.py`: AI/ML-style telemetry triage for
order-platform services, matching the posting's duty to apply AI/ML to
telemetry and dashboards to expedite troubleshooting. Per-service
telemetry windows (p95 latency, error rate, pod restarts, order failure
rate) are z-scored against a rolling baseline, ranked worst-first with
a likely-cause label and P1–P3 severity, and summarised as a dashboard
payload with severity counts and a needs-attention list. Invalid
windows (missing metrics, negative or NaN values) are rejected. 9 new
tests in `tests/test_telemetry_triage.py`; full suite 141 passing.
Honest limit: synthetic data only, modelled in-process — no live
Kubernetes cluster, telemetry pipeline or T-Mobile system runs, and no
production AI/ML-platform experience is claimed from this project.
