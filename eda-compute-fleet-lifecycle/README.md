# EDA Compute Fleet Lifecycle

Fleet lifecycle automation for large GPU/CPU compute fleets that run EDA
(chip-design) workloads — the control-plane logic behind provisioning,
cluster enrollment, staged firmware/OS upgrades, and automated break-fix
remediation.

Built for the NVIDIA Senior Software Engineer, Distributed Systems Engineer,
EDA Infrastructure role (JR2024825).

## What it does

- **Lifecycle state machine** (`fleet_lifecycle/lifecycle.py`) — provision,
  enroll into a scheduler, activate, drain, remediate, quarantine, and
  decommission. Illegal transitions raise an error instead of silently
  corrupting node state, and a node cannot return to service while unhealthy.
- **Staged upgrade rollouts** (`fleet_lifecycle/upgrades.py`) — canary batch
  first, then larger batches, with a health gate after each batch. If a batch
  fails the gate, the rollout stops and every upgraded node in that batch is
  rolled back; nodes that were never upgraded are never touched.
- **Break-fix remediation** (`fleet_lifecycle/remediation.py`) — diagnoses a
  node from its health signals (stale heartbeat, GPU errors, high GPU
  temperature, low disk, services down) and produces an ordered step plan with
  an owner per step. GPU-error faults escalate to quarantine for hardware
  repair instead of pretending the node is fixed.
- **Observability** (`fleet_lifecycle/telemetry.py`) — Prometheus-format
  metrics (nodes by lifecycle state, GPU errors, GPU temperature, heartbeat
  age) and alert rules (GPU temperature, GPU errors, stale heartbeat, low
  disk, services down).

## Demo

```bash
python run_demo.py
```

Builds a synthetic 10-node fleet across two sites, provisions and enrolls
every node, runs a staged OS upgrade (canary of 1, then batches of 4 — the
canary fails its health gate and is rolled back), remediates a GPU-error node
and a low-disk node back into service, and writes
`lifecycle_demo_report.json` and `fleet_metrics.prom`.

## Tests

```bash
python -m pytest tests/ -q
```

## Honest limits

- All data is synthetic and in-process. Nothing here talks to real hardware,
  schedulers (Slurm/LSF/Kubernetes), provisioning systems, or BMCs.
- It models the control-plane logic (state machine, rollout gates, remediation
  plans) — not production HPC cluster operations, GPU telemetry (DCGM),
  InfiniBand, or bare-metal provisioning.
- This is a different problem from the sibling project
  `gpu-cluster-node-readiness`, which checks whether a node is ready before
  validation. This project automates what happens to a node over its whole
  life: provisioning, enrollment, upgrades, break-fix, and retirement.
