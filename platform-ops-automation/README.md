# Platform Ops Automation

## Update Dec 16, 2026 — Python/AWS automation workflow (Fannie Mae JR3076)

Added `ops/aws_automation_workflow.py`: an SQS-like queue (visibility
timeout, redrive to a dead-letter queue, idempotent send), a Step
Functions-like workflow with retries and catch-to-notify, SNS-like
notifications, CloudWatch-like metric alarms, and agentic tool-calling
guardrails (allowlist, argument check, approval gate for destructive
tools). Synthetic and standard-library only: no real AWS account, Lambda,
ECS, Step Functions, SQS, SNS or CloudWatch service is called or claimed;
each component names the production service whose logic it mirrors.
13 new tests (`tests/test_aws_automation_workflow.py`).
Run: `python -m ops.aws_automation_workflow`.


A portfolio project for a Senior DevOps Engineer role: a containerized
Python web service plus the ops automation around it — Docker, Kubernetes
manifests, CI pipelines, log analysis, load testing, an incident
runbook, and AWS platform configuration checks (EKS, Kafka, RDS Aurora,
Cloud Foundation guardrails, storage and backup).

**Demo project. Synthetic traffic only. Not a real production platform.**
Nothing here is a claim about a real production system, and no real
incident history is described.

## Skills used

Only skills Dharma has verified: Python, Docker, Kubernetes, Jenkins /
GitLab CI, Linux, AWS concepts, SQL, Terraform (used in his roles and
hackathons, confirmed Nov 18, 2026), EKS, Vault. This project does **not**
claim Ansible, Cloudflare, or Prometheus/Grafana production experience.

## What is inside

- `service/app.py` — stdlib-only web service (`http.server`, no web
  framework). Endpoints: `/` (demo page), `/health` (JSON `ok`),
  `/metrics` (Prometheus text format: request count, latency histogram,
  error count). Latency simulation via the `LATENCY_MS` env var;
  error simulation via `ERROR_RATE`.
- `run_service.py` — starts the service on `$PORT` (default 8080).
- `docker/Dockerfile` — multi-stage build, non-root user, HEALTHCHECK
  on `/health`.
- `k8s/` — deployment (3 replicas, resource requests/limits, readiness
  and liveness probes), service, CPU-based HPA, ConfigMap, ingress
  (generic `platform-ops.example.com` placeholder host), plus
  `policies.yaml`: default-deny and allow-service NetworkPolicies, a
  PodDisruptionBudget (minAvailable 2), a namespace ResourceQuota, and
  a Secrets Store CSI SecretProviderClass for Azure Key Vault.
- `ci/` — GitHub Actions workflow (test, docker build, manifest
  validation) and a Jenkinsfile (Test / Build / Validate Manifests).
  No real deploy target.
- `ops/log_analysis.py` — parses synthetic access logs, computes the
  per-minute 5xx rate, flags minutes above a threshold, and provides
  p50/p95 latency helpers.
- `ops/reliability_dashboard.py` — aggregates synthetic per-request health
  signals into an operational health summary (availability, error rate,
  p95 latency, error-budget burn, per-service breakdown) and evaluates
  alert rules. The alert-rule shape mirrors Azure Monitor-style alert
  rules as a study; no production Azure use is claimed.
- `ops/alert_tuning.py` — alert-threshold tuning (added Nov 24, 2026,
  for a Site Reliability Engineer application): replays a labelled
  per-minute metric series against candidate thresholds, scores true
  positives, false positives and missed incidents for each one, and
  recommends the threshold that detects every incident with the fewest
  false positives. Synthetic data only; no real monitoring tool is
  contacted.
- `ops/observability_platform.py` — observability platform (added Nov 26,
  2026, for a Gusto Site Reliability Engineer application): correlates
  distributed traces, logs and metrics by trace id; detects anomalies
  with a rolling statistical baseline (z-score, not an AI model);
  ranks likely root causes by error-rate and latency lift against
  baseline; routes alerts by severity and blast radius (page / ticket /
  log); and rolls up per-service health for dashboards. Synthetic data
  only; no real observability tool (Datadog, Sentry, Splunk,
  OpenTelemetry collector, Prometheus server) is contacted and no
  production observability-platform experience is claimed.
- `ops/slo_capacity.py` — SLI/SLO and capacity planning (added Nov 24,
  2026, for an AppFolio Sr. Site Reliability & Infrastructure Engineer
  application): defines SLOs with error budgets, reports budget
  remaining/consumed, evaluates multi-window burn-rate alerts (fast burn
  pages on-call, slow burn opens a ticket), and forecasts capacity
  headroom with days-until-full and a scale-out recommendation.
  Synthetic data only; no real service or monitoring tool is contacted.
- `ops/datastore_adoption.py` — data-store adoption readiness (added
  Nov 24, 2026, for a Senior Cloud Infrastructure Engineer
  application): scores a candidate store (Vitess / ClickHouse / Redis
  shape) on replication, durable writes, backups and restore-test
  freshness, p99 read/write SLOs, observability hooks, failover-test
  freshness, encryption at rest and data residency, with an
  adopt / pilot / not-ready verdict. Synthetic data only; no real
  datastore is contacted and no production adoption experience is
  claimed.
- `ops/batch_control_plane.py` — batch processing control plane (added
  Nov 24, 2026, for the same role): checks queue depth, creation vs
  fulfillment throughput, stalled jobs, retry exhaustion and
  per-component fulfill p95, and reports headroom against a 10x
  growth target. Synthetic data only; no real job system is contacted
  and no production batch-platform experience is claimed.
- `ops/dr_check.py` — validates a disaster-recovery / failover readiness
  checklist (runbook review freshness, last failover test, backup
  verification freshness, on-call roster) and reports overall readiness.
- `ops/nosql_health.py` — checks a synthetic multi-node NoSQL cluster (nodes up, replication lag, p99 read latency, throughput headroom) and reports overall health. Demo data only; no production NoSQL experience is claimed.
- `ops/multicloud_iac.py` — validates a Terraform-style multi-cloud plan summary (resource tags, no open ingress, secrets via Vault, two-cloud redundancy), audits secret rotation freshness (90-day limit), and estimates cross-cloud transfer cost to pick the cheapest resilient path. Demo data only; no real cloud account is touched.
- `ops/cluster_lifecycle.py` — Kubernetes cluster lifecycle management
  (added Nov 28, 2026, for a Millennium Platform Engineer — Container
  Platform Engineering application): upgrade readiness (control-plane vs
  kubelet version skew per the Kubernetes support policy, node Ready
  checks, removed-API blockers, PodDisruptionBudget drain safety),
  Kyverno/OPA-style policy checks (default-deny NetworkPolicy, no root
  user, CPU/memory limits required, no `latest` image tags), and
  per-namespace CPU/memory capacity headroom with a scale-out hint.
  Synthetic cluster state only; no real cluster is contacted and no
  production Kubernetes operations experience is claimed.
- `ops/node_autoscaler.py` — Karpenter-style node autoscaling (added
  Dec 5, 2026, for a DoorDash Software Engineer, Compute application):
  best-fit placement of pending pods on existing nodes, provisioning
  of the cheapest node-pool instance type when nothing fits, reporting
  of pods larger than every instance type as unplaceable, and
  consolidation of under-used nodes whose pods can move elsewhere,
  with do-not-disrupt pods never consolidated. Run the demo with
  `python run_autoscaler_demo.py` (3 pods placed, 1 node consolidated,
  $0.20/hr saved on the synthetic fleet). Synthetic cluster state
  only; no real cluster is contacted and no production Kubernetes
  operations experience is claimed.
- `ops/gitops_drift.py` — GitOps drift detection: compares the desired
  state declared in the `k8s/` manifests with a live-state snapshot and
  reports drift in image tags, replica counts, environment variables and
- `ops/incident_response.py` — incident response for enterprise platform
  support: weekly on-call rotation, incident lifecycle (detected →
  triaged → mitigating → resolved → closed), SLA timers by severity,
  runbook steps per incident type, and ServiceNow-style ticket sync.
  resource limits, plus missing/extra resources. A rollout gate blocks a
  deploy while drift is unresolved or error-budget burn is over its limit.
  Also includes W3C `traceparent` parse/format helpers (the propagation
  format OpenTelemetry uses) for passing trace context between services.
  All live state is synthetic input; no real cluster is contacted and no
  production GitOps or observability deployment is claimed.
- `ops/host_bottleneck.py` — diagnoses a synthetic Linux host from CPU, IO wait, memory, load and disk-latency signals, answering "is it CPU? IO?" with a verdict and a next check. Demo data only.
- `ops/aws_platform_check.py` — validates a synthetic AWS platform
  config: EKS cluster (version, multi-AZ node groups, control-plane
  logging, secrets encryption, endpoint restriction), Kafka/MSK
  (broker count, replication factor, min.insync.replicas, storage
  encryption, TLS, pinned version), RDS Aurora (engine, backup
  retention, multi-AZ instances, storage encryption, deletion
  protection), Cloud Foundation guardrails (required tags, no public
  0.0.0.0/0 ingress, SSO/federation, CloudTrail) and storage/backup
  (backup plan, retention, vault encryption, recent successful backup,
  cold-storage lifecycle). Demo data only; no real AWS account or
  resource is contacted and no production AWS experience is claimed.
- `ops/load_test.py` — stdlib-only load test (urllib + threads) that
  reports totals, error rate, and p50/p95 latency. Exits non-zero with
  a clear message if the service is not running.
- `ops/fleet_systems.py` — Linux fleet systems automation for a
  data-center fleet (added Nov 24, 2026, for an Amazon SDE III System
  Development Engineering role): a host inventory (role, OS/kernel,
  packages, services), config-drift checks against a desired state,
  staged rollouts (canary 10%, then 50%, then 100%) with a CPU/memory
  health gate after each stage and automatic rollback of the failed
  stage, and a fleet summary by role and status. Demo data only; no
  real fleet is managed and no production systems-development
  experience is claimed.
- `run_fleet_demo.py` — end-to-end demo of the fleet module on a
  12-host synthetic fleet: drift report, staged rollout with a
  failing host, rollback, and fleet summary.
- `RUNBOOK.md` — incident runbook for "elevated 5xx from the web
  platform": triage, checks, rollback, post-incident review template.
- `terraform/` — Terraform/Terragrunt IaC for an AWS platform (added
  Dec 4, 2026, for a Merciv Senior DevOps Engineer, Platform
  Infrastructure application): reusable modules for VPC (private
  subnets, NAT, VPC flow logs), EKS (private API endpoint, encrypted
  secrets, managed node groups, core add-ons), and IAM
  (least-privilege cluster/node roles, a CI deploy policy with
  read-only ECR pulls on `*` and image pushes scoped to one
  repository), plus Terragrunt live configs for prod with S3 remote
  state and DynamoDB locking. Demo HCL only — no Terraform binary is
  invoked and no real AWS account is contacted.
- `terraform/azure/` — Azure platform module (added Dec 5, 2026, for a
  Merative Senior DevOps Engineer application): private AKS cluster
  with workload identity, network policy and autoscaling node pools;
  Key Vault with RBAC, purge protection and a private endpoint;
  Container Registry (Premium, admin user disabled, private endpoint);
  Storage, Redis, Service Bus and Cosmos DB data tiers; Log Analytics
  and Application Insights; VNet with separate AKS and private-endpoint
  subnets. Pooled multi-tenant and dedicated single-tenant deployments
  are both supported through the `tenant_mode` variable. Demo HCL only
  — no Terraform binary is invoked and no real Azure subscription is
  contacted.
- `ops/engops_triage.py` — Engineering Operations triage and release
  gates (added Dec 11, 2026, for a Microsoft Software Engineer,
  Engineering Operations IC2 application): deterministic incident
  triage from observed signals (unknown signals escalate to a human,
  never guessed), customer-impact scoring, and a proactive release
  gate where failed, missing, or not-run checks all block. This is the
  auditable guardrail layer an LLM-powered workflow would call; it is
  not itself an LLM, contacts no model or cloud service, and claims
  no production EngOps/Azure experience. Synthetic data only.
  Tests: `python -m pytest tests/test_engops_triage.py -q`.
- `ops/engops_release_gate.py` — deterministic release gate (Dec 17,
  2026): blocks when error rate exceeds 1%, validation failed,
  rollback is not ready, or customer impact is unknown. Unknown
  evidence blocks, never passes. Synthetic data only.
  Tests: `python -m pytest tests/test_engops_release_gate.py -q`.
- `ops/agent_platform.py` — multi-tenant agent platform service component
  (added Dec 7, 2026, for an Oracle Senior Platform Software Engineer
  application, Generative AI Agent Platform Service): versioned service
  contracts with a compatibility check (removing a required field or
  making an optional field required is breaking), compatibility-safe
  remediation plans (wave rollout when compatible, pin-and-migrate with
  dual-run when breaking), per-tenant adoption guidance, per-surface
  error budgets with page/ticket thresholds, a retry policy with bounded
  exponential backoff, a deterministic circuit breaker, and capacity
  headroom forecasts from daily usage. Run it as
  `python -m pytest tests/test_agent_platform.py -q` (20/20 tests pass).
  Synthetic tenants, services and traffic only; no real OCI service is
  contacted and no production platform operation is claimed.
- `ops/sdk_compat.py` — SDK and integration-framework compatibility
  (added Dec 7, 2026, for an Oracle Senior Platform Software Engineer
  application, req 351125, Seattle): semantic-version parsing and
  comparison, compatibility checks between SDK releases (removing a
  required field, removing a non-deprecated optional field, or making an
  optional field required is breaking; adding fields and dropping
  already-deprecated optional fields is compatible), a registry of SDK
  releases and pinned downstream consumers, step-by-step upgrade paths
  that never jump over a major version, and per-consumer migration
  guidance. Run it as `python -m pytest tests/test_sdk_compat.py -q`
  (21/21 tests pass). Synthetic SDKs, services and consumers only; no
  real Oracle SDK or customer is contacted and no production platform
  operation is claimed.
- `ops/azure_platform_check.py` — Azure platform configuration checks
  (added Dec 5, 2026, for the same Merative application): AKS version,
  private API, workload identity, network policy, multi-zone node
  pools, autoscaling and control-plane/node upgrade skew; Key Vault
  RBAC, purge protection, private endpoint and network default-deny;
  Container Registry admin user, private endpoint and Premium SKU;
  a dev/test monthly cost model with a budget alert; healthcare
  data-safety rules (synthetic data only, PHI-safe telemetry, secrets
  only from Key Vault, audit logging); and pooled vs dedicated
  tenancy checks. Run it as `python -m ops.azure_platform_check`
  (25/25 checks pass on the demo config). Demo data only; no real
  Azure subscription is contacted and no production Azure experience
  is claimed.
- `ops/cloud_enablement.py` — Cloud Operations Enablement layer (added
  Dec 6, 2026, for an Adobe Software Development Engineer 3
  application, Req R173821): Terraform Enterprise workspace runs with
  policy checks (required tags, approved regions, no public ingress,
  monthly cost cap) that block a run when any check fails; GitHub
  Enterprise CI/CD pipeline runs that stop at the first failed stage;
  Vault-style secret leases with issue/renew/revoke and expiry;
  Teleport-style short-lived privileged-access grants that never
  authorize after expiry; a weekly 24x7 on-call rotation with
  primary → secondary → manager escalation; compliance control
  reporting across FedRAMP, SOC2, ISO27001, HIPAA and PCI; and
  multi-datacenter / multi-cloud capacity headroom checks. Run the
  demo with `python run_cloud_enablement_demo.py` (run applied, 4/4
  pipeline stages pass, 6/7 controls pass, AWS us-west-2 flagged
  tight at 87.5% used). Demo data only; no Terraform binary is
  invoked, no GitHub/Vault/Teleport service is contacted, and no
  production Vault/Teleport operations experience is claimed.
- `terraform/tfe/workspace.tf` — Terraform Enterprise workspace example
  for the same application: cloud block, variables and required tags.
  Demo HCL only — no Terraform binary is invoked and no Terraform
  Enterprise account is contacted.
- `ops/iac_lint.py` — structural linter for the HCL above: balanced
  braces/brackets, no tabs, no hard-coded secrets, every
  resource/module/data block labeled, `required_version` pinned, and
  Environment/Owner/CostCenter tags present; Terragrunt files must
  carry inputs or a remote_state block. Run it as
  `python -m ops.iac_lint_check` (39/39 checks pass).
- `ops/iam_guardrails.py` — IAM least-privilege and secrets-rotation
  guardrails over plain-dict policies: no wildcard actions on wildcard
  resources, no admin actions, sensitive actions (iam/kms/
  secretsmanager/sts) must carry a Condition, no write actions on
  `Resource: "*"`, secrets rotated within 90 days, roles used within
  90 days. Run it as `python -m ops.iam_guardrail_check` (6/6 checks
  pass). Demo data only; no real AWS account is contacted and no
  production IAM posture is claimed.
- `ci/github-actions.yml` — GitHub Actions CI: HCL lint, IAM
  guardrails, pytest, Kubernetes manifest validation, Docker build
  and a `/health` smoke test of the built image.

## How to run

```bash
pip install -r requirements.txt
python run_service.py
# then: curl http://127.0.0.1:8080/health
#       curl http://127.0.0.1:8080/metrics
```

Docker:

```bash
docker build -f docker/Dockerfile -t platform-ops:latest .
docker run -p 8080:8080 platform-ops:latest
```

Kubernetes (demo manifests only — no cluster is provisioned here):

```bash
kubectl apply -f k8s/
```

Log analysis and load test:

```bash
python -m ops.log_analysis
python ops/load_test.py --url http://127.0.0.1:8080 --requests 100 --concurrency 10
```

## Tests

```bash
PYTHONPATH=. python -m pytest -q   # 370 tests
```

## Supply-chain security + GitLab CI + Helm (added Dec 9, 2026, for CrowdStrike — Experienced Platform Engineer, R30811)

- `ops/supply_chain.py` — the artifact-integrity half of the role's
  supply-chain requirements: every artifact gets a SHA-256 digest, a
  provenance record (builder, source repo and commit, build steps,
  materials — the SLSA shape), and an HMAC-SHA256 signature
  (demonstration-grade stand-in for Sigstore/cosign); `gate_artifact`
  refuses unsigned artifacts, content that no longer matches its
  digest, and artifacts with missing or incomplete provenance;
  `build_manifest` / `verify_manifest` check a whole release at once
  (digest, size, and manifest-digest checks). 14 tests in
  `tests/test_supply_chain.py`: a signed, provenanced artifact passes
  the gate; unsigned, wrong-key, tampered-content, and
  missing-provenance artifacts are all blocked; a swapped release
  entry is caught by the manifest check.
- `ci/gitlab-ci.yml` — the reusable GitLab CI template the platform
  hands to service teams (lint → test → build → supply-chain gate →
  deploy), mirroring `ci/github-actions.yml` with a Helm lint and the
  supply-chain gate before any deploy step.
- `helm/platform-service/` — the Helm chart for the demo service
  (Chart.yaml, values.yaml, templates for the Deployment and Service),
  the reusable deployment abstraction with the same golden-path
  defaults as `k8s/` (3 replicas, resource requests/limits,
  /health probes).

## SAN storage platform: capacity, benchmarks, backup/DR (added Dec 9, 2026, for Marathon Petroleum — Senior Platforms Engineer, Compute, Storage & Virtualization, 00025348)

- `ops/storage_platform.py` — the storage half of the role: `StoragePool`
  (utilization, headroom, IOPS headroom, days-to-85%-threshold forecast
  from daily growth), `benchmark_check` (observed IOPS vs rated capacity
  and latency vs budget), `capacity_plan` (90-day horizon; ok /
  plan-expansion / urgent per pool), and `BackupPlan` +
  `validate_backup_plan` (backup interval vs RPO, verification freshness,
  restore-test freshness, replication lag vs RTO, failover-test freshness).
  `storage_report` prints the one-page capacity + benchmark + backup/DR
  report; `run_storage_demo.py` runs it on synthetic pools. Demo run:
  san-prod-a 62.0% used, threshold in 76.7 days (plan-expansion);
  san-prod-b 86.3% used (urgent, IOPS headroom 14%); failover test 99 days
  old (fail). 15 tests in `tests/test_storage_platform.py`.
- Honest limits: synthetic pools and plans only — no real SAN array,
  storage hardware, or backup system is contacted, and no production
  storage-engineering experience is claimed. SAN, DR, and capacity work
  here is local simulation of the patterns the role asks for.

## GitOps promotion + shared-cluster batch admission (added Dec 9, 2026, for DRW — Platform Engineer, Greenhouse 8469580)

- `ops/gitops_promotion.py` — the GitOps half of the role: Argo CD-style
  Application sync status (Synced / OutOfSync / Degraded from image,
  replica and unhealthy-pod drift), Kargo-style promotion through
  dev -> staging -> prod stages that stop at the first unsynced stage
  or a missing approval, and Argo Rollouts-style canary steps
  (10% -> 25% -> 50% -> 100%) that roll back to the previous stable
  revision when the observed error rate is over the 1% threshold.
  12 tests in `tests/test_gitops_promotion.py`.
- `ops/batch_queue.py` — the batch half of the role: a Kueue-style
  ClusterQueue with a shared CPU/memory quota; `admit_jobs` admits
  Spark Operator jobs in priority order while the quota fits and holds
  the rest as pending with a plain reason; `preempt_for` plans
  preemption of the lowest-priority admitted jobs so a high-priority
  job can fit; `workflow_binding` checks the Airflow / Argo Workflows
  integration (workflow named, queue label matches, namespace served);
  `quota_report` shows per-namespace usage and flags a namespace over
  its fair share so one team's batch workloads cannot crowd out
  another's. 12 tests in `tests/test_batch_queue.py`.
- Honest limits: synthetic applications, queues and jobs only — no
  Argo CD, Kargo, Argo Rollouts, Kueue, Spark Operator, Airflow or
  Argo Workflows service is contacted, no real cluster is touched,
  and no production GitOps or batch-platform experience is claimed.
  The modules model the patterns the role operates; the resume does
  not claim production Argo CD, Vault, Ansible or on-premises
  Kubernetes operations.

## Infra Execute request triage (added Dec 10, 2026, for CoreWeave — Software Engineer, Infrastructure Execute, GH 4734118006)

- `ops/infra_execute_triage.py` — the first-line infrastructure-support
  workflow: requests from Slack, Jira and office hours are classified
  (kubernetes / terraform-iac / ci-cd / cloud / database / access /
  observability) and severity-scored (sev1–sev4); well-scoped requests
  with a repro resolve first-line, the rest escalate with a clear,
  reproducible hand-off (summary, numbered repro steps, logs/config
  checked, already attempted). Recurring requests (same normalized
  signature, 3+) become automation + runbook candidates ranked by
  toil minutes, and `toil_report` totals requests, resolve/escalate
  split, category/channel mix and recoverable toil. Demo:
  `python3 -m ops.infra_execute_triage` — 7 synthetic requests, 5
  resolved first-line, 2 escalated, one 4x recurring CI interrupt
  worth 80 toil minutes. 9 tests in
  `tests/test_infra_execute_triage.py`; full suite 370 passed.
- Honest limits: synthetic requests only — no Slack, Jira, Kubernetes,
  Terraform, Argo CD, CircleCI or cloud account is contacted, and no
  production support/on-call rotation experience is claimed. Go,
  ClickHouse and CircleCI are not used or claimed; the automation
  here is Python/Bash-shaped, matching the verified skill set.

## Cloud application modules (added Dec 10, 2026, for HPE — Cloud Software Developer, req 1216528)

- `ops/cloud_app_modules.py` — the cloud-developer workflow: register a
  cloud application module per its feature specification (runtime
  Python/Java/Golang/JavaScript, pinned semver image tag, CPU/memory
  limits, replicas, health path, vault:// secret references), validate
  it against security policies (no public ingress without authentication,
  no plaintext secrets, no `latest` tag, resource caps), generate a test
  plan from the feature spec (smoke, security, config and per-feature
  cases) and run it as automated test cases, deploy only policy-clean
  fully-tested modules, and debug deployed modules by error rate
  (healthy / watch / roll back over a 5% threshold). Demo:
  `python3 -m ops.cloud_app_modules`. 12 tests in
  `tests/test_cloud_app_modules.py`; suite 349 passed excluding
  `tests/test_platform_ops.py` (yaml missing in the local venv,
  pre-existing environment issue).
- Honest limits: synthetic modules only — no HPE system, cloud account,
  or real deployment is contacted, and no production cloud-platform
  experience is claimed. The module models the patterns the role
  describes in Python, matching the verified skill set.

## Service-platform paved-road onboarding (added Dec 11, 2026, for Nike — Software Engineer II, Service Platform, R-98475)

- `ops/service_platform_onboarding.py` — the self-serve onboarding gate
  of an internal developer platform that deploys stateless web
  services, functions (HTTP/SQS/SNS triggers) and scheduled jobs: a
  team submits a service spec and the platform validates team-owned
  namespace RBAC (cluster-admin and unknown roles blocked), ingress
  host/visibility and certificate expiry (under 14 days blocked, under
  30 warned), pinned image tags, GitOps manifest path, deploy regions
  (single-region warned), metrics/traces/logs observability wiring,
  `vault://`-only secret references, replicas, health path and a named
  on-call owner, returning errors, warnings and a 0-100 readiness
  score; `onboard` batches specs into ready/blocked with a ready
  ratio. Demo: `python3 -m ops.service_platform_onboarding` — one
  READY service (score 100), one BLOCKED (score 11, 11 errors).
  12 tests in `tests/test_service_platform_onboarding.py`; full suite
  392 passed.
- Honest limits: synthetic specs only — no Kubernetes cluster, AWS
  account, ArgoCD, Crossplane, Istio or cert-manager is contacted, and
  no production operator/CRD, Go, or on-call rotation experience is
  claimed. The module models the paved-road patterns in Python,
  matching the verified skill set.

## Multi-tenant PaaS guardrails (added Dec 11, 2026, for Box — Software Engineer III, Platform as a Service (Kubernetes), Req R03444)

- `ops/paas_tenant_guardrails.py` — the admission-time checks a
  Kubernetes Platform-as-a-Service team runs before a tenant workload
  lands on the shared platform: admission validation in the shape of a
  validating webhook / OPA-Gatekeeper policy (pinned image tags,
  non-root, no privileged or host-network containers, named service
  account for workload identity, CPU/memory requests and limits inside
  platform caps, readiness+liveness probes), tenant isolation
  (default-deny NetworkPolicy plus ResourceQuota with 90% headroom),
  reliability checks (PodDisruptionBudget leaves a replica during
  voluntary disruptions; HPA min/max/target-CPU bounds), golden-path
  Helm values validation before rendering, and cost rightsizing hints
  from synthetic p95 usage. Demo: `python3 -m ops.paas_tenant_guardrails`
  — one tenant ADMITTED with a CPU rightsizing hint, one REJECTED with
  12 listed violations. 15 tests in
  `tests/test_paas_tenant_guardrails.py`; full suite 420 passed.
- Honest limits: synthetic tenant specs only — no Kubernetes cluster,
  Helm release, ArgoCD, Istio/Linkerd, Calico, Prometheus or cloud
  account is contacted, and no production PaaS operations, operator/
  controller, or on-call rotation experience is claimed. The module
  models the platform patterns in Python, matching the verified skill
  set (Kubernetes, Terraform, Helm charts in `helm/`, EKS, CI/CD).

## Live-event EKS traffic readiness (added Dec 11, 2026, for Comcast/FreeWheel — Site Reliability Engineer - Infrastructure, Req R449910)

- `ops/eks_traffic_readiness.py` — the pre-event go/no-go checks an SRE
  runs before a high-profile live streaming/advertising event on
  Amazon EKS: pods needed from forecast request rate with 30%
  headroom, HPA ceiling and pre-scale floor, node-group pod capacity,
  ALB healthy-target ratio (90% minimum), Route 53 health-check and
  failover-record wiring, security-group guardrails (no admin port
  open to 0.0.0.0/0), and IAM least-privilege (no wildcard actions,
  no unscoped `*` resource). Demo:
  `python3 -m ops.eks_traffic_readiness` — one service GO (52 pods
  needed for 20,000 rps), one NO-GO with 6 listed blockers.
  13 tests in `tests/test_eks_traffic_readiness.py`; full suite
  420 passed.
- Honest limits: synthetic specs only — no AWS account, EKS cluster,
  load balancer, Route 53 zone or Terraform/Ansible run is contacted,
  and no production SRE, Go, Ansible or on-call rotation experience
  is claimed. The module models the readiness patterns in Python,
  matching the verified skill set (Python, AWS, EKS, Kubernetes,
  Terraform, Jenkins).

## Cloud-native reconciler (added Dec 12, 2026, for Box — Software Engineer III, Cloud-Native Platform (Kubernetes), Greenhouse 8477213)

- `ops/cloud_native_reconciler.py` — pure-Python model of platform
  control-loop reasoning over synthetic dicts: desired-vs-observed
  reconciliation (ordered scale / roll-image / update-config actions,
  converged only when ready replicas meet desired, exponential
  backoff 5s doubling capped at 300s), hybrid-HA zone placement
  checks (>=2 zones, no zone over 60% of replicas, a replica survives
  losing the largest zone), and first-check triage lists for synthetic
  symptoms (CrashLoopBackOff, ImagePullBackOff, unschedulable,
  DNS failure, PVC pending). Demo:
  `python3 -m ops.cloud_native_reconciler`. 13 tests in
  `tests/test_cloud_native_reconciler.py`.
- Honest limits: synthetic specs only — no Kubernetes cluster,
  operator/controller, admission webhook, ArgoCD, Istio/Linkerd,
  Calico, Prometheus or cloud account is contacted, and no production
  platform operations or on-call experience is claimed.
