# Multi-Tenant Workflow Platform

A portfolio project for a **Senior Software Developer, Data Platform** role (Rocket Companies / Redfin Data Tooling style). It models the platform layer behind a shared workflow orchestration service — the kind of internal platform that many engineering, analytics, and ML teams depend on to build, schedule, discover, and run data pipelines.

**All data is synthetic.** No real company, tenant, or pipeline data is used, and nothing here is a claim about any real system. There is no live Kubernetes cluster or Airflow install: the pod specs and run plans are generated as data so the platform logic can be tested end to end.

## Problem statement

When one orchestration platform serves many teams, the platform team has to solve problems no single team sees:

- **Tenant isolation** — one team's DAGs, namespaces, and quotas must never leak into or starve another team's.
- **Safe scheduling** — DAGs must be validated (no cycles, no dangling dependencies) before they run, planned in dependency order, backfilled by date, and retried with backoff — all inside the tenant's concurrency and daily-run quotas.
- **Kubernetes execution** — every task run becomes a pod in the tenant's own namespace, with resource requests, labels, and run identity passed as environment.
- **Discovery and lineage** — engineers need one catalog across stores (Postgres, Snowflake, S3, Kafka) that answers "what feeds this dataset, and what breaks if it changes?"
- **Self-service support** — most platform failures are one of a few known patterns (OOM, timeout, connectivity, permissions, schema change, upstream failure). A diagnostics helper classifies a failed run from its exit code and log tail and suggests the fix, so users get an answer before paging the platform team.

## What is inside

```
workflow_platform/
  dags.py         Task/Dag model, validation (cycles, unknown deps), tenant registry
  scheduler.py    Run planning in topo order, backfill planning, retry backoff, quotas
  runs.py         Long-running orchestration runs: launch, queue, pause/resume, checkpoints,
                  idempotency, per-tenant rate limits, dead-lettering
  k8s.py          Pod-spec and ResourceQuota generation per tenant namespace
  catalog.py      Dataset catalog, store connectors, lineage and impact analysis
  diagnostics.py  Failure classification with suggested actions and retry advice
run_demo.py       End-to-end demo: two tenants, run plans, pod spec, lineage, diagnosis,
                  plus a long-running orchestration run with pause and resume
tests/            Pytest suite covering every module
```

## Workday Orchestrate update (December 2026)

The runtime side of the platform — the part that launches, executes, queues,
pauses and resumes orchestrations — was added for a Software Engineer,
Workday Orchestrate Platform role. `workflow_platform/runs.py` adds:

- **Long-running runs** (`OrchestrationRun`): a run executes step by step and
  checkpoints after every step, so a run that lasts hours can be paused and
  resumed from its checkpoint without re-running a finished step.
- **Idempotent launch** (`RunQueue.launch`): launching with an idempotency key
  that already exists returns the original run instead of starting a
  duplicate — the same guarantee a message-broker consumer needs when a
  delivery is retried.
- **Back-pressure** (`RunQueue`): each tenant's launch queue has a cap; a full
  queue rejects new launches instead of growing without bound.
- **Fairness** (`TokenBucket`, `RunQueue.dispatch_next`): dispatch hands out the
  next queued run only when a concurrency slot and per-tenant rate budget
  exist, so one tenant cannot starve the others.
- **Safe retries and dead-lettering**: failures retry with capped exponential
  backoff (`retry_schedule`); a run that exhausts its attempts is moved to a
  dead-letter list instead of being retried forever.

This is a local Python model of those behaviours, not a claim of production
Scala/Kotlin, Kafka, or AWS experience: the queue and the token bucket are
in-memory, and the README says so wherever it matters.

## Maintenance lifecycle update (December 2026)

Built for a Senior Software Engineer, Full Stack .NET / Azure / Power
Platform role (Marathon Petroleum, req 00023291): the posting modernises
the end-to-end maintenance lifecycle through a unified, data-driven
platform. `workflow_platform/maintenance.py` adds that shape in Python:

- **Guarded work-order lifecycle** (`WorkOrder`): draft → planned →
  scheduled → in_progress → completed → closed, with illegal moves
  rejected, high/critical work gated on an approver before execution,
  and actual hours/cost recorded on completion.
- **Maintenance plans** (`MaintenancePlan`): groups work orders per
  asset and site inside a crew-hour budget, orders the open backlog
  critical-first, and reports the on-time completion rate (share of
  finished work at or under estimate).
- **Entity store** (`EntityStore`): Dataverse-style typed tables with
  required fields, choice fields, an audit trail, and row-level
  security by business unit (a unit writes only its own rows; admin
  writes any row).
- **REST connectors** (`RestConnector`): deterministic stand-ins that
  record outbound calls and dedupe retries by idempotency key — no
  network, no credentials.
- **Solution pipeline** (`SolutionPipeline`): ALM promotion dev → test
  → prod, one environment at a time, gated on passing tests (test/prod)
  and approval (prod).

Honest limits: this is a Python model of those behaviours, not a claim
of production Power Platform, Dataverse, C#, .NET, or Azure experience
— the store is in-memory and the connectors record calls instead of
sending them, and the README says so wherever it matters.

## Run it

```bash
python run_demo.py
python -m pytest tests/ -q
```

## Skills used

Only verified skills: Python, Kubernetes concepts, Docker concepts, SQL/data-platform design, testing with Pytest. This project does **not** claim production Airflow, Helm, dbt, or Datadog experience — the orchestration model here is original Python code, and the README says so wherever it matters.
