# MLOps Production Platform

An end-to-end MLOps platform for a production ML team — the infrastructure
that sits between a trained model and the users who depend on it: experiment
tracking, a versioned model registry with a promotion gate, CI/CD for ML
with rollback, containerized serving on Kubernetes, Terraform AWS
infrastructure, monitoring with SLOs, and a GenAI/AgentOps layer (LLM
evaluation, tracing, guardrails, cost tracking).

Built as a portfolio project for the Unum Senior MLOps Engineer
application (req 836516). All data is synthetic and seeded; no real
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
- **Infrastructure as code** (`mlops/infra.py`, `terraform/`, `k8s/`) —
  Terraform for AWS (versioned S3 artifact store, Aurora MLflow
  database, EKS cluster, ECR registry) and Kubernetes Deployment/Service
  manifests (3 replicas, CPU/memory limits, readiness + liveness
  probes, pinned image tag); validators check both without a live
  cloud account or cluster.
- **Monitoring** (`mlops/monitoring.py`) — rolling p50/p95/p99 latency
  and error rates per version, SLO checks with named breaches, and
  Prometheus-format metric export.
- **AgentOps** (`mlops/agentops.py`) — groundedness evaluation for RAG
  answers (every claimed number must appear in the cited context), PII
  and prompt-injection guardrails, span tracing for agent runs, and
  per-call token cost tracking against a budget.

## Run it

```bash
python3 run_demo.py            # end-to-end demo: track -> register -> gate -> serve -> monitor -> AgentOps
python3 -m pytest -q           # test suite
```

The demo trains a small logistic model on 400 seeded synthetic rows
(accuracy 0.9925), promotes it through the gate, serves 50 requests with
a 20% canary, runs the CI/CD pipeline, validates the Terraform and
Kubernetes definitions, and finishes with an LLM groundedness check,
guardrail screens and a cost summary.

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
    infra.py                # Terraform + Kubernetes validators
    monitoring.py           # latency/error stats, SLOs, Prometheus export
    agentops.py             # RAG groundedness, guardrails, tracing, cost
  tests/
    test_tracking.py
    test_registry.py
    test_serving.py
    test_cicd.py
    test_infra.py
    test_monitoring.py
    test_agentops.py
```

## Honest limits

Synthetic data only; the model is a plain-Python logistic regression, not
a production model. The serving layer, CI/CD pipeline and IaC validators
are modelled in-process — there is no live AWS account, Kubernetes
cluster, MLflow server, or LLM behind them, and the project claims no
production traffic, real deployments, or anything about any real
company's systems. The project demonstrates MLOps platform work for
this role; it is NOT claimed as job experience on the resume.
