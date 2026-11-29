# Model Release Validation Platform

A platform for validating AI model releases before they reach production —
the kind of system the AI Infrastructure Model Services and Customer Plane
team runs: model quality evaluation, API validation pipelines, automated
quality gates, and Continuous Release infrastructure with rollback.

Built as a portfolio project for the Microsoft Software Engineer II, AI
Infrastructure (Model Services & Customer Plane) application, Job
200068115. All models, prompts, and data are synthetic and seeded; no real
model, API, or customer data is used, and nothing here is a claim about
any real Microsoft system.

## The problem

A new model version can look fine on a benchmark and still break
production: it invents a figure in a reasoning answer, misses a refusal
it should have made, calls the wrong tool in an agentic workflow, drops
a field a client depends on, or regresses against the version it
replaces. Each failure is small on its own; together they are what
Copilot and Foundry users actually experience. This platform catches
those failures before the release, with a named reason for every stop.

## What it does

- **Stand-in models** (`release_validation/models.py`) — deterministic
  rule-based backends for a four-provider ecosystem (OpenAI, Anthropic,
  Models as a Service, Microsoft AI), each pinned to a version with
  seeded faults. No API calls; a real model plugs into the same
  `respond(prompt)` interface.
- **Eval suites** (`release_validation/evals.py`) — 12 synthetic cases
  across reasoning, multimodal, agentic, and safety workflows, with
  rule-based graders (required facts, expected tool, refusal
  correctness) and per-workflow pass rates.
- **API validation** (`release_validation/api_validation.py`) — contract
  checks on every response (required fields, latency budget, choices
  shape, error shape) plus cross-version compatibility: a removed
  required field or an unaliased rename is flagged as breaking.
- **Quality gates** (`release_validation/gates.py`) — overall pass-rate
  minimum (90%), per-workflow minimums (75%), clean API validation, and
  no regression beyond 5% against the baseline version. A failed gate
  names the exact check.
- **Continuous Release** (`release_validation/release.py`) — staged
  rollout (dev → staging → production) that promotes a stage only while
  its gates hold; a failed gate stops the release and rolls back every
  stage already promoted, so a bad engine never reaches production.
- **Telemetry** (`release_validation/telemetry.py`) — Prometheus-format
  metrics (eval pass rates, gate verdicts, release outcomes) and alert
  rules (low pass rate, safety failure, release rollback).

## Run it

```bash
python3 run_demo.py
```

The demo evaluates the MAI v2.0 candidate against the OpenAI v1.4
baseline, validates its API contract, runs the quality gates, and drives
the staged release. The candidate carries seeded regressions (an invented
figure, a missed refusal), so its gates fail and the release rolls back
at staging. Writes `release_validation_report.json` and
`platform_metrics.prom`.

## Tests

```bash
python3 -m pytest tests/ -q
```

## Honest limits

Synthetic data only; the models are deterministic stand-ins, not real
LLMs. The platform models the validation logic in-process — it is not a
real distributed service, has no real Kubernetes, Azure, or model-hosting
integration, and claims no production model evaluation, API traffic, or
release history.
