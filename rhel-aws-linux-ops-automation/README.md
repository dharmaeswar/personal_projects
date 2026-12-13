# RHEL / AWS Linux Operations Automation

A portfolio project for the **Ameriprise — Cloud Engineer (R26_4393-1)** application
(Remote / Minneapolis MN, posted Nov 25, 2026). It models the operations logic of
the role: administering Red Hat Enterprise Linux 8 servers across on-premises
data centers and AWS, staged patching, OS hardening, AWS workload checks,
monitoring, backup/DR verification, ITIL records, and Ansible-style automation.

**Honest scope:** this is a Python model of the *operations logic* (inventory,
patch state machines, hardening rules, AWS config checks, alerting, backup
verification, ITIL records, playbook validation). It is NOT real RHEL 8
administration and does NOT touch real servers, real AWS accounts, or real
Ansible: all servers, volumes, alarms and incidents are synthetic and seeded,
and the AWS checks run over plain data structures, not live AWS APIs. Nothing
here describes a real company's infrastructure or a real production incident.
Python standard library only.

## Skills used

Only skills Dharma has verified: Python, Bash, Linux, SQL, Git, PyTest,
Jenkins / GitLab CI, Kubernetes, Terraform, EKS, AWS concepts (EC2, EBS, VPC,
IAM, CloudWatch, Auto Scaling), Ansible (worked with in his roles and
hackathons, confirmed Nov 18, 2026). This project does **not** claim
enterprise RHEL 8 sysadmin depth, ServiceNow production use, or live AWS
administration — those are gaps on the author's record, stated plainly in the
application notes.

## What it does

- **Inventory** (`rhel_ops/inventory.py`) — register RHEL 8 servers with
  environment, AWS region/AZ, instance type, EBS volumes, VPC/subnet and IAM
  role. Duplicate hostnames and non-RHEL-8 versions are rejected; servers move
  through `provisioned → active → maintenance → decommissioned`.
- **Staged patching** (`rhel_ops/patching.py`) — patch plans roll out in
  canary, 25%, then 100% batches with a health gate after each batch. A failed
  gate stops the rollout and rolls back the batch; servers never patched are
  never touched.
- **Hardening** (`rhel_ops/hardening.py`) — OS hardening checks over a server
  config: SSH root login off, password auth off, SELinux enforcing, firewall
  enabled, unneeded services stopped, kernel parameters set. Each check yields
  a pass/fail finding with severity.
- **AWS workload checks** (`rhel_ops/aws_workloads.py`) — config checks for
  EC2 (EBS encryption, tags, allowed instance types), VPC security groups (no
  0.0.0.0/0 on SSH/RDP), IAM roles (no access keys older than 90 days),
  CloudWatch alarms present, and Auto Scaling groups with
  min ≤ desired ≤ max.
- **Monitoring** (`rhel_ops/monitoring.py`) — health evaluation from CPU,
  memory, disk and service samples; alert rules with thresholds and severity;
  alerts carry the metric, the value and the threshold that fired.
- **Backup / DR** (`rhel_ops/backup.py`) — backup policy checks: snapshot
  schedule present, last successful backup inside the RPO, restore test inside
  the RTO window; a compliance report lists what passes and what is overdue.
- **ITIL records** (`rhel_ops/incidents.py`) — incident, change, problem and
  service-request records with legal state transitions, SLA due times and CMDB
  update entries. Illegal transitions raise instead of corrupting record state.
- **Ansible playbooks** (`rhel_ops/ansible.py`) — a playbook model: tasks with
  a module (`dnf`, `service`, `template`, `file`, `command`), host groups and
  handlers. Dry-run validation flags unknown modules, missing handlers and
  tasks targeting unknown groups; a simulated run is idempotent — the second
  run reports no changes.

- **Capacity planning** (`rhel_ops/capacity.py`, added Dec 10, 2026 for the
  Adobe Production Service Engineer 3 application, R173852) — least-squares
  trend over daily utilization samples per host/resource, forecast days
  until an 85% saturation threshold, critical/warning/ok capacity alerts,
  and a fleet report ordered by soonest saturation. Synthetic samples only;
  no real host or monitoring system is contacted. This models capacity
  logic — it is not production RHEL/SUSE administration or production
  Ansible experience, which remain gaps on the author's record.

## Layout

- `rhel_ops/inventory.py`, `patching.py`, `hardening.py`,
  `aws_workloads.py`, `monitoring.py`, `backup.py`, `incidents.py`,
  `ansible.py`, `capacity.py`, `cli.py`
- `run_demo.py` — end-to-end demo (fleet of 8 servers, patch plan, hardening,
  AWS checks, alerts, backup report, ITIL records, playbook run)
- `tests/` — pytest suite

## Run it

```bash
python3 -m pytest tests/ -q
python3 run_demo.py
python3 -m rhel_ops.cli --help
```

## Implementation / go-live readiness (`rhel_ops/implementation.py`)

Added Dec 10, 2026 for an Implementation Engineer application. Models the
checks before a platform go-live, over plain data structures only — no real
hosts, clients, or connectivity protocols are touched, and no exchange/FIX
connectivity or client-delivery experience is claimed:

- **Environment validation** — client hostname (FQDN), supported Java
  version (11/17/21), app port range, required env vars (`JAVA_HOME`,
  `APP_HOME`, `LOG_DIR`, `CONFIG_DIR`), absolute directory paths, and a
  real Git branch; every problem is listed in a stable order.
- **Staged checklist** — `provision → configure → integrate → test →
  sign_off → go_live`, completed strictly in order; `configure` is refused
  while the environment config is invalid, and stages can be blocked with
  a reason and later unblocked.
- **Shell runbook rendering** — deterministic Bash (`set -euo pipefail`)
  exporting the env vars, checking the Java version, checking out the Git
  branch, creating directories, and probing the app port.
- **Readiness report** — JSON-ready GO / NO-GO verdict with config
  problems, completed/next stages, blockers, and progress percent.

Covered by `tests/test_implementation.py` (12 tests; 88 in the full suite).

## Mixed Linux/Windows fleet + rotating shifts (`rhel_ops/mixed_fleet.py`)

Added Dec 12, 2026 for the SIG Associate Linux/Windows Engineer,
Platform Services application (req 15710, Bala Cynwyd PA). Models the
operations logic of a platform-services rotation over synthetic data
only — it does not administer real Linux/Windows servers, run
PowerShell/Bash on real hosts, or touch real trading infrastructure,
and no production Windows administration depth is claimed:

- **Mixed fleet registry** — Linux and Windows hosts with roles;
  duplicate hostnames and unknown OS values are rejected; per-OS counts.
- **Health triage** — CPU/memory/disk threshold breaches (warning, then
  critical 10 points past threshold) and down services (always
  critical), returned severity-ordered with the host OS named.
- **Rotating shifts** — daily rotation through Production Lead
  (7:00-16:00), core (9:00-18:00) and Late Support (11:00-20:00) with
  exactly one lead and one late engineer per day, shift-coverage lookup
  by hour, and plain-text handover notes listing open triage items.

Covered by `tests/test_mixed_fleet.py` (12 tests; 100 in the full suite).

## HPC batch queue (`rhel_ops/hpc_queue.py`)

Added Dec 12, 2026 for the NXP Entry Level HPC/Linux DevOps Engineer
application (Austin TX). Models HPC queueing decisions over synthetic
data only — no real Slurm/LSF scheduler, cluster, or job is contacted,
and no production HPC scheduler administration is claimed:

- **Fair-share ordering** — pending jobs ranked by priority plus aging,
  minus each user's recent usage share.
- **Resource fit + backfill** — jobs start only where free CPUs/memory
  fit; smaller jobs backfill when a higher-ranked job cannot be placed.
- **Guardrails** — walltime limits, oversized-job and duplicate
  rejection, node draining for maintenance.
- **Queue health** — utilization, pending/running/rejected counts and
  longest wait for operator reporting.

Covered by `tests/test_hpc_queue.py` (11 tests; 111 in the full suite).
