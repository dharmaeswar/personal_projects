# Event Streaming Platform Ops

A portfolio project for messaging / middleware platform roles. It
builds and operates the kind of platform the role supports: a
multi-broker event-streaming cluster with EventBridge-style routing,
SNS/SQS-style queues, a dead-letter queue, Infrastructure as Code
(Terraform, Ansible, Chef), health monitoring, disaster-recovery
failover, and middleware security (CVE patch-plan validation,
TLS/PKI hardening, least-privilege ACL checks) — all simulated
locally. First built for a Best Buy Engineer II — Messaging,
Middleware & Cloud Platforms role; extended Nov 27, 2026 with the
security module for an OCC Associate Principal, Software
Engineering: Middleware application; extended Nov 30, 2026 with a
telemetry data-pipeline module for a Cisco Senior Software Engineer,
Data Pipelines application (req 2022467).

**Demo project. Synthetic data only. No real AWS, Kafka, MSK, RabbitMQ
or IBM MQ service is called.** Nothing here is a claim about a real
production platform, and no real incident history is described.

## Skills used

Only skills Dharma has verified: Python, Bash, Linux, SQL, Terraform
(used in his roles and hackathons, confirmed Nov 18, 2026), EKS,
Kubernetes, Jenkins, Git, PyTest. Kafka event pipelines were built at
AMDOCS (Spring Boot + Kafka streaming usage events between billing and
rating systems). PySpark is verified (used across his roles and
hackathons). This project does **not** claim production Chef or
Ansible experience, production MSK/EventBridge/SQS operation, or IBM MQ
or RabbitMQ production experience — those parts are local simulations
and declarative manifests written to show how the platform is run.
The telemetry module models Spark-style transforms and Flink-style
windowing in plain Python; it does not claim production Spark or
Flink operation, and it does not claim Elasticsearch or Grafana
production experience — the sink emits Elasticsearch-style JSON
documents and the observability report mirrors Grafana-style
thresholds, both computed locally.

## Problem statement

Application teams need reliable, event-driven communication between
services, but a messaging platform fails in specific ways: a broker
goes down, a consumer falls behind, a bad message loops forever, or a
whole availability zone is lost. Each failure needs a different answer
— replica promotion, lag alerts, a dead-letter queue, or an AZ
failover — and the platform's configuration has to be declared as code
so the same setup can be reviewed, tested and rebuilt.

This project models that platform end to end:

- **Streaming cluster** (`messaging/brokers.py`) — topics with
  partitions replicated across 3 brokers in 3 AZs; produce/consume by
  offset; consumer-group lag; under-replicated and leaderless
  partition detection.
- **Routing** (`messaging/routing.py`) — EventBridge-style event
  patterns, SNS fanout to SQS queues, RabbitMQ topic-exchange
  matching (`*` / `#`), and DLQ redrive after max receives.
- **IaC** (`iac/`) — a declarative platform manifest plus Terraform
  (MSK, SQS, SNS, EventBridge rule), Ansible (broker provisioning)
  and Chef (broker configuration) artifacts, all checked by
  `messaging/iac.py` in CI: replication ≥ 3 across 3 AZs, encryption
  at rest, retention bounds, DLQ required on every queue.
- **Health** (`messaging/health.py`) — snapshot of brokers, lag, queue
  and DLQ depths; alerts for broker down, leaderless partitions,
  consumer lag, queue depth and DLQ messages.
- **DR** (`messaging/dr.py`) — AZ failure simulation with replica
  promotion, RTO estimate (5 min promotion, +30 min rebuild), and a
  readiness check (3 AZs, RF 3, no partition confined to one AZ).
- **Security** (`messaging/security.py`) — scanner-finding triage by
  severity, CVE patch-plan validation (CVEs listed, pre/post-patch
  checks, non-production validation, rollback plan), TLS/PKI
  hardening checks (TLS version, weak ciphers, certificate expiry,
  mutual TLS, encryption at rest), least-privilege ACL checks, and a
  combined patch-readiness verdict.
- **Telemetry data pipeline** (`telemetry_pipeline/`, added Nov 30,
  2026 for Cisco req 2022467) — Kafka-style streaming ingest of
  synthetic network-device telemetry from the broker cluster, with
  validation and a dead-letter list; Spark-style transforms
  (dedupe by event id, counter-to-rate conversion with reset
  detection, hourly tumbling windows, watermark with late data kept
  and flagged); a partitioned warehouse sink (SQLite tables by event
  date, idempotent loads) plus Elasticsearch-style index documents;
  Grafana-style observability (throughput, lag, dead-letter rate,
  alert rules); and Kubernetes Deployment/Service/ConfigMap
  manifests for the ingest and transform workers
  (`telemetry_pipeline/k8s/deployment.yaml`).
- **Runbooks** (`runbooks/`) — AZ failover and DLQ drain procedures.

## What is inside

- `messaging/brokers.py` — Kafka-style cluster, topics, partitions, lag
- `messaging/routing.py` — event patterns, fanout, queues, DLQ, exchanges
- `messaging/iac.py` — manifest, Ansible and Chef validators
- `messaging/health.py` — health snapshot, alerts, capacity report
- `messaging/dr.py` — AZ failure simulation, failover, DR readiness
- `iac/platform.yaml` — desired state (source of truth for the demo)
- `iac/terraform/main.tf` — MSK cluster, SQS queues + DLQ, SNS, rule
- `iac/ansible/playbook.yml` — broker host provisioning
- `iac/chef/recipe.rb` — broker host configuration
- `runbooks/az-failover.md`, `runbooks/dlq-drain.md`
- `run_demo.py` — full walk-through (see below)
- `messaging/security.py` — finding triage, patch plans, TLS/ACL checks
- `telemetry_pipeline/` — telemetry events, ingest, transforms,
  warehouse sink, observability, Kubernetes manifests
- `run_telemetry_pipeline.py` — telemetry pipeline walk-through
- `tests/test_event_streaming_platform.py` — 37 tests
- `tests/test_telemetry_pipeline.py` — 20 tests

## Run it

```bash
pip install -r requirements.txt
python -m pytest tests/ -q        # 57 tests
python run_demo.py                # full walk-through
python run_telemetry_pipeline.py  # telemetry pipeline walk-through
```

Demo output (summary): DR readiness passes; 120 synthetic order
records produced to the `orders` topic; 12 high-value order events
fanned out to the notifications queue; 1 poison message redriven to
the DLQ after 3 failed receives; 120 records consumed with lag back
to 0; an AZ failure promotes 5 partitions with 0 lost and a 5-minute
RTO; the AZ is then restored. The security section triages 1 high +
1 medium open finding, finds no blockers on a complete patch plan,
no TLS findings on a hardened config, 1 critical ACL violation
(wildcard write) in the demo data, and a patch-readiness verdict of
ready once findings are fixed and ACLs are scoped.

Telemetry pipeline demo output (summary): 240 synthetic readings
produced plus 3 poison records; 243 consumed (240 clean, 3
dead-lettered with reasons); a simulated uncommitted first attempt
re-delivers the batch and the transform drops 240 duplicate event
ids; 12 hourly window aggregates built; warehouse tables written
idempotently; 12 search-index documents emitted; consumer lag back
to 0; no error-spike alert, because window error counts are new
errors (counter deltas), not raw counter values. One warning fires:
the dead-letter rate of 1.23% from the 3 poison records exceeds the
1% threshold, which is the alert working as designed.

## Limits, stated plainly

- The cluster, queues and exchanges are in-memory Python models, not
  real Kafka/MSK/SQS/RabbitMQ. They prove the logic (partitioning,
  lag, routing, failover), not throughput or durability at scale.
- The Terraform/Ansible/Chef files are declarative artifacts for
  review and local validation; they are never applied to a real
  account by this project.
- The 5-minute RTO is the runbook estimate for leader promotion in
  this simulation, not a measured production failover time.
- The telemetry pipeline runs on in-memory models and SQLite, not a
  real Kafka/Spark/Flink cluster, warehouse, or search service. It
  proves the pipeline logic (validation, dedupe, windowing, late
  data, idempotent loads, alerts), not throughput at petabyte scale.
  The Kubernetes manifests are declarative artifacts, never applied
  to a real cluster by this project.
