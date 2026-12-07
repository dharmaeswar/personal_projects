# Batch Compute Engine

A custom distributed batch compute engine in the style of Aurora's BatchAPI:
a Python SDK over a core engine that manages the lifecycle of millions of
batch tasks on top of Kubernetes-style node primitives — with its own
fair-share scheduler, distributed locking and throttling, failure isolation,
monitoring, and an AV-to-Offboard (AV2O) style simulation-test harness.

Built for the Aurora Innovation **Software Engineer II, Compute** role
(Ashby 30053b24, Louisville, CO). Extended Dec 7, 2026 for the DoorDash
**Software Engineer, Compute** role (Greenhouse 8448683, San Francisco /
Seattle) with a Karpenter-style autoscaler and SLO tracking — the
platform work that role's Compute team does (Kubernetes platform,
reliability and scale, monitoring, metrics and automation).

## What it does

- **Task lifecycle** (`batch_engine/tasks.py`) — queued → admitted → running
  → succeeded / failed / cancelled, with retries. Illegal transitions raise
  instead of silently corrupting state.
- **Fair-share scheduler** (`batch_engine/scheduler.py`) — picks the next task
  from the tenant with the lowest dominant resource share (DRF-style across
  CPU, memory, GPU), then bin-packs it onto the tightest-fit node. When
  nothing fits, a lower-priority task from an over-share tenant may be
  preempted so an under-share tenant can run.
- **Cluster membership** (`batch_engine/cluster.py`) — heartbeat-based failure
  detection; a dead node only affects the tasks that were running on it,
  which are rescheduled instead of cascading across the cluster.
- **Distributed locking and throttling** (`batch_engine/locks.py`) —
  lease-based locks with fencing tokens (a stale holder cannot release a
  lock it no longer owns) and per-tenant token-bucket throttles that cap
  admission bursts.
- **Engine loop** (`batch_engine/engine.py`) — each tick advances running
  tasks, recovers stale nodes, admits throttled/locked tasks, and schedules
  in fair-share order.
- **Python SDK** (`batch_engine/sdk.py`) — `submit_job` / `wait` / `cancel_job`
  / `list_jobs` over the core engine, mirroring the Python-SDK-over-core split.
- **Monitoring** (`batch_engine/monitoring.py`) — Prometheus-format metrics
  (queue depth, node utilization, tenant dominant share, preemptions) and
  alert rules (queue backlog, hot nodes, stale heartbeats, dead nodes).
- **Simulation test harness** (`batch_engine/simtest.py`) — define integration
  scenarios between virtual vehicles and backend services, deploy them as
  batch jobs, and report pass/fail per scenario.
- **Cluster autoscaling** (`batch_engine/autoscaler.py`, added Dec 7, 2026)
  — Karpenter-style provisioning and consolidation: an admitted task that
  fits on no alive node triggers scale-up with the cheapest instance type
  that fits it (small / medium / large / xlarge, up to a node cap; a task
  larger than every type is never provisionable), and an empty node the
  autoscaler provisioned is removed after sitting idle past its TTL,
  at most one removal per tick (disruption budget), never the last node.
  The static base fleet is never consolidated away.
- **SLO tracking** (`batch_engine/slo.py`, added Dec 7, 2026) — queue-wait
  p50/p95 and placement success rate per admitted task, evaluated against
  objectives (default p95 wait ≤ 10 ticks, placement success ≥ 95%) and
  exported in Prometheus format with the other metrics.

## Demo

```bash
python run_demo.py
```

Three tenants (perception data processing, simulation, ML training) share a
3-node fleet; a node dies mid-run and its tasks are rescheduled; an AV2O
simulation suite runs three virtual-vehicle integration tests; a 4-GPU
burst job arrives that fits on no node and the autoscaler provisions for
it; metrics, alerts, SLOs and a `batch_demo_report.json` are printed at
the end.

## Demo results (Dec 7, 2026 run, seeded and reproducible)

- 10 tasks submitted, 10 succeeded, 0 failed; 1 node failure recovered
  (its GPU job was rescheduled onto a provisioned node, not lost).
- 3/3 simulation scenarios passed.
- Autoscaler: 2 nodes provisioned (one for the rescheduled GPU job after
  the node failure, one for the 4-GPU burst job), 2 removed by
  consolidation; fleet back to the static 3 nodes.
- SLOs: queue-wait p50 1 tick, p95 1 tick (objective ≤ 10 ticks);
  placement success 100% over 11 attempts (objective ≥ 95%).
- 0 preemptions in this run: work that would have waited for a victim
  was placed on provisioned capacity instead.

## Tests

```bash
python -m pytest tests/ -q
```

48 tests (32 original + 16 new for the autoscaler and SLO layers).

## Honest limits

- Everything is simulated and in-process: task "execution" is a tick
  countdown, not real processes, and there is no real Kubernetes cluster,
  cloud account, or GPU. The project models the control-plane logic
  (lifecycle, scheduling, locking, throttling, failure handling,
  autoscaling, SLOs), not production operation of a compute fleet.
  The autoscaler provisions modelled nodes from instance-type templates;
  it calls no cloud API.
- The engine core is written in Python. The role asks for deep Golang
  expertise for the core systems; this project does not claim Go experience
  — it demonstrates the engine design and the Python SDK layer in the
  language the author uses daily.
- The sibling project `eda-compute-fleet-lifecycle` automates node
  provisioning, upgrades and break-fix for a fleet; this project is a
  different problem — the batch task scheduler and execution engine that
  runs *on* a fleet.
