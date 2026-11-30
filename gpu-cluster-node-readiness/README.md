# GPU Cluster Node Readiness

A portfolio project for the **NVIDIA — AI Infrastructure Engineer, NVIS (JR2030522)** application: a pre-validation readiness toolkit for large-scale Linux GPU/HPC clusters. It checks node readiness, scheduler health, GPU availability, and critical cluster services before a validation run; exports Prometheus-format telemetry; evaluates Alertmanager-style alert rules; and separates infrastructure faults from workload or test issues, producing remediation actions and a runbook.

**Demo project. All data is synthetic and local.** Nothing here talks to a real cluster, scheduler (SLURM), GPU, or DCGM. The nodes, GPUs, and scheduler states are in-memory objects built by `run_demo.py` and the tests. This project models the *logic* of readiness checks, metrics, alerts, and diagnosis — it does not claim production HPC/SLURM cluster operations, GPU telemetry (DCGM), InfiniBand/RoCE/NVLink work, or bare-metal provisioning experience.

## Skills used

Only skills Dharma has verified: Python, Linux, Bash-style operational automation, PyTest, Jenkins/GitLab CI, Kubernetes (EKS) exposure, SQL, data-quality and drift checks. This project does **not** claim Ansible, Prometheus/Grafana production use, SLURM administration, DCGM, or bare-metal HPC operations — those are JD requirements flagged as gaps in the application notes.

## What is inside

- `cluster_readiness/node.py` — node, GPU, scheduler, and cluster snapshot models (SLURM-style node states: idle, allocated, down, drained, unknown; GPU health, temperature, memory, error counts; heartbeat freshness).
- `cluster_readiness/checks.py` — pre-validation readiness checks: per-node readiness (state, heartbeat, disk, CPU, memory, failed/hot GPUs, services down), scheduler health, GPU availability, cluster services; overall pass/warn/fail verdict and blocking reasons.
- `cluster_readiness/telemetry.py` — Prometheus text-format metrics export (node/GPU totals, per-GPU temperature and memory, per-node disk/CPU) and Alertmanager-style alert rules (GPU temperature, GPU errors, low disk, node down, scheduler unresponsive) with warning/critical severities.
- `cluster_readiness/diagnosis.py` — fault diagnosis: a failing readiness check means an infrastructure fault (with remediation actions and owners); a failed job on a healthy cluster means a workload/test issue; a failed job with no error and no failing check is unclear. Renders a plain-text runbook.
- `run_demo.py` — demo on a synthetic 8-node cluster: 1 node down, 1 GPU reporting errors, 1 node low on disk, 1 node drained, 1 service down. Writes `readiness_demo_report.json`.

## Run

```bash
python3 -m pytest tests/ -q
python3 run_demo.py
```

## Demo results

- Verdict: **FAIL — validation run is blocked** (node-06 down, GPU errors on node-04).
- Failing checks: node-04 (GPU failed), node-06 (down, stale heartbeat).
- Firing alerts: 4 — GpuErrorsDetected (critical), NodeDown (critical), GpuTemperatureHigh (warning), NodeDiskSpaceLow (warning).
- Diagnosis: infrastructure fault, with remediation actions (drain the faulty nodes, open a hardware ticket, check scheduler service) and a runbook.
- Cluster totals: 8 nodes, 64 GPUs, 47 available (down/drained/failed excluded).

## Honest limits

- Synthetic snapshots only; no real SLURM, GPU, DCGM, InfiniBand, or cluster management platform is involved.
- Thresholds (85C GPU temperature, 60 s heartbeat, 10% disk free) are demo defaults, not vendor guidance.
- The Prometheus output is text in the exposition format; nothing scrapes it and no Alertmanager receives the alerts.
- The runbook is generated text, not an operational procedure used on a real cluster.
- The incident queue, filesystem/fabric checks, and maintenance planner are local models of operational workflows: no real ticketing system, Lustre/GPFS filesystem, RDMA fabric, or scheduler is driven, and the project does not claim production HPC operations experience. The acknowledge-SLA "steps" are demo clock ticks, not minutes.
