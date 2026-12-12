# Network Telemetry Data Pipelines + Transport Automation

A Python portfolio project at the intersection of network engineering,
software automation, and data pipelines — updated Dec 10, 2026 for the
T-Mobile Engineer, Software – Transport Automation and Orchestration
role (REQ352972, Bellevue WA): software that automates implementation
of transport network designs, workflow orchestration, automated
testing, CI/CD-style engineering practices, and observability.

**Demo project. Synthetic data only.** No real network, device,
carrier, customer, or production system is involved, and no device is
ever contacted. Framework semantics (Kafka / Flink / Spark style) are
modelled in-process; no broker or cluster is claimed.

## Transport automation and orchestration

`telemetry/transport_automation.py` turns a transport design (intent)
into an automated, auditable provisioning workflow:

- **Design validation** — site pair, bandwidth (0–400 Gbps), VLAN
  1–4094, latency budget, and redundancy mode (`none` / `1+1` /
  `diverse`) are checked before anything runs; invalid designs are
  rejected with plain-word errors and no steps execute.
- **Capacity reservation** — redundant designs reserve double
  capacity; the site-pair link inventory is checked up front, so an
  over-subscribed design fails fast instead of mid-provisioning.
- **Workflow planning** — an ordered plan (validate → reserve capacity
  → provision links → configure QoS → verify telemetry → activate),
  each step carrying a deterministic idempotency key and a named
  rollback action. A dry-run mode emits the full plan without
  executing it.
- **Orchestrated execution** — transient device failures (timeouts)
  retry up to a bounded limit; permanent failures (rejected config)
  roll back completed steps in reverse order. Re-running a completed
  design is an idempotent replay, never a second provisioning.
- **Observability** — every run writes an audit log (completions,
  retries, rollbacks with idempotency keys) and the orchestrator
  exposes run metrics: runs, completed, rolled back, rejected,
  retries, replays, success rate.

## Telemetry pipelines

- `telemetry/events.py` — seeded synthetic device telemetry (interface
  counters, latency, packet loss, CPU/memory) with exactly 4 planted
  bad rows for quality checks.
- `telemetry/streaming.py` — Kafka-style partitioned topic keyed by
  device id, per-consumer-group offsets, at-least-once re-delivery,
  dead-letter queue after repeated failures.
- `telemetry/transforms.py` — Flink-style event-time tumbling windows
  with watermark, allowed lateness, and exactly-once dedupe, plus a
  Spark-style batch backfill that recomputes a day's aggregates.
- `telemetry/warehouse.py` — date-partitioned warehouse loads, gold
  aggregate table, query-cost estimates, latest-state and
  top-error-device queries.

## Tests

```bash
python -m pytest tests/ -q
```

16 tests cover design validation, capacity checks, workflow planning
and idempotency keys, successful runs, transient-retry recovery,
reverse-order rollback, retry exhaustion, rejection, dry-run,
idempotent replay, and the observability summary.

## SIM/eSIM lifecycle + cloud migration + agentic ops (Dec 12, 2026)

Added for the AT&T Sr Specialist Wireless Cloud Engineer role
(R-130984, Bothell WA): modernization and cloud migration of wireless
platforms managing SIM/eSIM lifecycles, migration testing/validation/
troubleshooting, and automation / agentic AI for platform reliability.
Demo logic only — synthetic profiles and cloud targets; no real
carrier, SIM/eSIM, subscriber, or AWS/Azure/GCP account is touched.

- `telemetry/sim_lifecycle.py` — SIM/eSIM profile registry with
  validated ICCID (19–20 digits, 89 prefix) and IMSI (15 digits),
  duplicate rejection, and a lifecycle state machine
  (manufactured → provisioned → active ⇄ suspended → retired;
  illegal jumps and exits from retired are rejected with history kept).
- Cloud-migration validation: a plan must name a target cloud
  (aws/azure/gcp), a positive wave size, and pre-cutover checks
  (data reconciliation, lifecycle smoke test, rollback plan) before
  any wave runs; oversized waves are rejected whole, and retired,
  unknown, or already-migrated profiles are reported with reasons,
  never silently skipped.
- Agentic ops triage: a deterministic rule engine over health signals
  (provisioning error rate, stuck-suspended profiles, activation
  latency p95, migration reconciliation mismatches) proposes actions
  ordered by severity with the triggering evidence attached. Actions
  are proposed, never auto-executed — a human approves first, the
  same propose/approve split an LLM agent with tools would use.

13 new tests (`tests/test_sim_lifecycle.py`); full suite 29 passing.
