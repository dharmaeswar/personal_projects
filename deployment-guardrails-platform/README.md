# Deployment Guardrails Platform

A portfolio project for a backend / continuous-delivery role
(Affirm's Developer Productivity team style). It models the platform
side of shipping software: instead of checking one release, it
checks the whole fleet. Services declare deployment templates, a
policy engine validates each template against shared guardrails, a
fleet dashboard scores every service's safety, every decision lands
in an audit log, and an on-call helper routes alerts and builds
keep-the-lights-on checklists.

**All data is synthetic and local.** No real services, deployments,
or production traffic are involved, and nothing here is a claim about
any real company's systems.

## What it does

- **Deployment-template registry**
  (`deployment_guardrails/templates.py`) — services declare how
  they want to deploy: health checks, CPU/memory limits, canary
  stages, rollback plan, on-call owner and backup, and the planned
  deploy time. Templates load from `services.json` and tolerate
  missing fields.
- **Policy engine** (`deployment_guardrails/policies.py`) — six
  guardrails run over each template: readiness + liveness health
  checks present, CPU/memory limits declared and inside the
  platform caps (4 cores, 8192 MB), rollback plan naming a previous
  version with steps and automated rollback enabled, canary stages
  starting at 5% or less, increasing strictly, and ending at 100%,
  a primary on-call owner plus a different backup owner, and no
  deploy inside a change-freeze window (weekends, or 22:00-06:00
  UTC). Any failed guardrail rejects the template and every
  violation is listed.
- **Fleet rollout dashboard** (`deployment_guardrails/fleet.py`) —
  per-service rollout status (deployable / at risk / blocked) and a
  0-100 safety score from guardrail pass rate (40 pts), SLO health
  (30 pts), remaining error budget (20 pts), and open incidents
  (10 pts). SLO breaches and exhausted error budgets are flagged.
- **Audit log** (`deployment_guardrails/audit.py`) — every
  deployment decision is recorded in SQLite
  (`fleet_data/guardrails.db`): who asked, what was decided, when,
  and which guardrails failed. Queryable by service and by date,
  with a rejection count.
- **On-call helper** (`deployment_guardrails/oncall.py`) — alert
  routing rules map severity to who gets paged, the channel, and
  the escalation delay (sev1 pages the owner + incident commander
  and escalates in 5 minutes; sev4 becomes a ticket). The
  keep-the-lights-on checklist generator fills in a service's own
  availability, error budget, incidents, and last policy decision.
- **Health endpoint** (`deployment_guardrails/health_server.py`)
  — stdlib-only HTTP service exposing `/health` (fleet evaluation
  summary: services checked, deployable, blocked, guardrail
  violations, average safety score) and `/ready` (200 when the
  service registry loads). Read-only: probing it never writes to
  the audit log. Run it with
  `python -m deployment_guardrails.health_server --port 8080`.
- **Container image** (`Dockerfile`) — multi-stage build on
  `python:3.12-slim`, non-root user (uid 10001), `HEALTHCHECK`
  against `/health`, serves the health endpoint on port 8080.
- **Kubernetes manifests** (`k8s/`) — Deployment (3 replicas,
  readiness probe on `/ready`, liveness probe on `/health`,
  resource limits 2 CPU / 4096Mi, inside the platform's own caps),
  ClusterIP Service (internal only, port 8080), and a
  HorizontalPodAutoscaler (3–9 replicas on 70% CPU).
- **Terraform module** (`terraform/main.tf`) — AWS infrastructure
  for the service: ECR repository (immutable tags, scan on push),
  ECS cluster (Container Insights on), Fargate task definition and
  service with a deployment circuit breaker and automatic rollback,
  task execution IAM role, CloudWatch log group, and a security
  group that allows port 8080 only from inside the VPC
  (`assign_public_ip = false`). Subnets are looked up from the
  default VPC at plan time, not hard-coded. Demo template only: no
  real AWS account is contacted and no state backend is configured.
- **Multi-workspace Terraform** (`terraform/workspaces.tf`,
  `terraform/environments/`) — one configuration for three
  environments: the workspace name (`dev`, `staging`, `prod`)
  picks task count, log retention, and Container Insights from a
  settings map (dev: 1 task, 7-day logs, Insights off; staging:
  2 tasks, 30-day logs; prod: 3 tasks, 90-day logs, Insights on),
  and each workspace has its own tfvars file
  (`environments/dev.tfvars`, `staging.tfvars`, `prod.tfvars`).
  An unknown workspace falls back to staging, never silently to
  prod sizing. Apply with `terraform workspace select <name> &&
  terraform apply -var-file=environments/<name>.tfvars`.
- **Incident RCA** (`deployment_guardrails/rca.py`) — after an
  incident closes, the responder records what broke, a
  chronological timeline, the root cause, and one action item per
  cause, and the renderer produces a Markdown RCA. Every guardrail
  that failed during the incident gets a matching lasting-fix
  action item (health-check, limit, rollback, canary, on-call, or
  change-freeze failure each maps to its fix), so the same failure
  cannot come back through the same hole; validation flags a
  missing root cause, an out-of-order timeline, a resolution
  before detection, or an RCA with nothing assigned to fix it.
  Run it with `python3 run_rca.py`.
- **Burn-rate alerting + remediation** (`deployment_guardrails/burn_alerts.py`)
  — multi-window multi-burn-rate alerting over each service's SLO:
  a page needs BOTH a 1h fast burn at or above 14.4x and a 6h
  sustained burn at or above 6.0x, so one spiky hour never pages
  on its own; a 72h slow burn at or above 1.0x files a ticket
  before the budget quietly runs out. It also projects how many
  hours the remaining error budget lasts at the current burn rate
  and how traffic growth would move the burn rate (a rough linear
  projection, stated as such). The remediation planner names the
  safest first step — roll back after a recent deploy, scale out
  when there was none, capacity review for a slow burn — and every
  action is a dry-run plan that needs explicit confirmation; nothing
  is executed against real infrastructure. On the demo windows it
  pages billing-worker (16.0x over 1h, 7.0x over 6h, budget already
  exhausted, rollback planned) and tickets search-api (1.8x slow
  burn, capacity review planned). Run it with
  `python3 run_burn_alerts.py`.
- **Konnect SRE layer — multi-region, data layer, gateway & mesh, SLOs**
  (`deployment_guardrails/multi_region.py`,
  `data_layer.py`, `gateway_mesh.py`, `observability.py`) — the
  reliability view for a global multi-region SaaS platform: each
  region is scored healthy / degraded / down on availability,
  p99 latency, error rate and cross-region replication lag, and a
  failover plan is checked for readiness (last drill passed and
  within 90 days, RTO 60 minutes or less, RPO 300 seconds or
  less). The data layer checks each store the way it actually
  fails — PostgreSQL on connection saturation, replication lag
  and backup age; Redis on cache hit rate, evictions and memory;
  ClickHouse on query p99 and pending merges; Druid on ingestion
  lag and unloaded segments. Gateway routes are scored on upstream
  latency, upstream error rate, upstream health and plugin health,
  and mesh services are checked for mTLS, current policy and a
  healthy sidecar. SLO tracking records good/total SLI events,
  reports the error budget remaining as a percentage, pages on a
  deep breach and tickets on a miss, and renders the ratios and
  targets as Prometheus-format gauges for scraping. On the demo
  data the platform is down (ap-southeast-1 below 99%
  availability), Redis is failing on hit rate and evictions, the
  billing route is down on an unhealthy upstream, and search-api
  misses its SLO with its error budget spent. Run it with
  `python3 run_konnect_reliability.py`.
- **Fleet report** (`deployment_guardrails/report.py`) — one text
  report for the whole fleet, with violations per service and the
  checklist for the riskiest service.
- **Build and test analytics** (`deployment_guardrails/build_analytics.py`)
  — reads synthetic CI run records (`ci_runs.json`, 20 runs over the
  four demo services) and answers the question the Developer
  Infrastructure team asks: what is slowing engineers down? It
  computes a per-test flake rate, flags flaky tests (pass and fail
  across runs) separately from broken tests (fail on every run),
  ranks build stages by total time, estimates the minutes lost to
  test-stage retries, and ranks the fixes most likely to give time
  back. On the demo data it finds two flaky tests
  (`test_payment_retry` and `test_search_ranking`, each failing 2 of
  5 runs, 40% flake rate), one broken test (`test_billing_tax`,
  5 of 5 runs), and the test stage as the slowest (5,597s, 48% of
  all CI time); the top-ranked fix is cutting the test stage,
  worth an estimated 18.7 minutes over the 20 runs. Run it with
  `python3 run_analytics.py`.
- **AI-assisted release investigation**
  (`deployment_guardrails/release_investigation.py`) — when a
  release is blocked, it classifies the likely cause from the CI log
  lines and failed gates (test failure, unsafe migration, config
  drift, stale dependency, capacity limit, missing rollback plan),
  lists the evidence with a confidence score, and writes the next
  steps. It also builds the structured prompt for an LLM-assisted
  deep dive — the deterministic classification as context, the log
  excerpt, and the questions the model must answer — so the model's
  output is checked against the known cause instead of trusted
  blindly. No model is called; the prompt is built, not sent. Toil
  is measured on a stated assumption (manual triage 45 min, assisted
  10 min): the demo investigation saves 35 min, a 77.8% cut. Run it
  with `python3 run_devex.py`.
- **Shared context standards**
  (`deployment_guardrails/context_standards.py`) — checks each
  repo's AGENTS.md / CLAUDE.md against the five required sections
  (Overview, Build, Test, Deploy, Ownership), flags references to
  retired services or files that no longer exist, generates a
  starter context file from the service registry, and reports
  adoption across repos. On the demo repos, adoption is 1/3
  (33.3%): search-api is missing Deploy and Ownership, and
  billing-worker still references the retired legacy-billing
  service. Run it with `python3 run_devex.py`.

## Results of a run

`python3 run_platform.py` evaluates four demo services from
`services.json`:

```
Services checked: 4  Deployable: 3  Blocked: 1  Guardrail violations: 6
Average safety score: 81.2/100  Audit entries today: 4  Total rejections on record: 1
  checkout-api v2.4.0: deployable (safety 100/100, 6/6 guardrails)
  search-api v3.1.0: deployable (safety 95/100, 6/6 guardrails)
  billing-worker v1.9.2: blocked (safety 30/100, 0/6 guardrails)
  payments-api v4.2.1: deployable (safety 100/100, 6/6 guardrails)
```

- **checkout-api v2.4.0** — 6/6 guardrails, SLO met (99.950% vs
  99.900%), 62% error budget left, no incidents: safety 100/100.
- **search-api v3.1.0** — 6/6 guardrails, but SLO breached
  (99.820% vs 99.900%) and 1 open incident: safety 95/100.
- **billing-worker v1.9.2** — 0/6 guardrails: no readiness/liveness
  checks, 8 CPU cores and 16384 MB over the platform caps, manual
  rollback only, canary starting at 25%, no backup on-call owner,
  and a Saturday 23:00 UTC deploy inside the freeze window. SLO
  breached (99.310% vs 99.500%), error budget exhausted, 2 open
  incidents: safety 30/100, blocked.
- **payments-api v4.2.1** — 6/6 guardrails, SLO met, 45% error
  budget left: safety 100/100.

The report lands in `fleet_reports/fleet-report.txt` and the audit
log in `fleet_data/guardrails.db` (4 decisions recorded, 1 rejection).

## How to run

```bash
pip install -r requirements.txt   # pytest + pyyaml (tests only); runtime is stdlib
python3 run_platform.py           # demo: guardrails, fleet scores, audit log, report
python3 run_analytics.py          # demo: flaky tests, broken tests, slowest stages, ranked fixes
python3 run_rca.py              # demo: one incident rendered as a Markdown RCA
python3 run_burn_alerts.py      # demo: burn-rate alerts (1 page, 1 ticket) + remediation plans
python3 run_konnect_reliability.py  # demo: regions, data layer, gateway/mesh, SLOs + Prometheus export
python3 run_devex.py              # demo: release investigation + context-standards adoption
python3 -m pytest -q              # 157 tests (18 platform + 15 deployment artifacts + 12 build analytics + 14 RCA + 22 burn alerts + 15 multi-region + 14 data layer + 12 gateway/mesh + 11 observability + 13 release investigation + 11 context standards)
python3 -m deployment_guardrails.health_server --port 8080   # /health, /ready
```

## Layout

```
deployment_guardrails/
  templates.py   deployment-template registry (declared configs)
  policies.py    policy engine: six platform guardrails
  fleet.py       fleet dashboard: status, safety score, SLO / budget
  audit.py       SQLite audit log of deployment decisions
  oncall.py      alert routing + keep-the-lights-on checklists
  report.py      fleet text report generator
  health_server.py  stdlib HTTP service: /health and /ready endpoints
  build_analytics.py  CI analytics: flaky/broken tests, stage times, ranked fixes
  rca.py       incident RCA: timeline, root cause, guardrail fixes, action items
  burn_alerts.py  burn-rate alerting: page/ticket thresholds, budget-exhaustion projection, remediation plans, capacity projection
  multi_region.py  multi-region reliability: region scoring, failover readiness, platform verdict
  data_layer.py  data-layer health: PostgreSQL, Redis, ClickHouse, Druid checks
  gateway_mesh.py  gateway route scoring + mesh posture (mTLS, policy, sidecar)
  observability.py  SLI/SLO tracking, error-budget remaining, Prometheus-format export
  release_investigation.py  AI-assisted release investigation: cause classification, evidence, next steps, LLM prompt
  context_standards.py  shared context standards: AGENTS.md checks, stale refs, starter files, adoption report
run_platform.py  runner: registry -> guardrails -> fleet -> audit -> report
run_analytics.py  runner: CI runs -> flaky tests, stage times, ranked improvements
run_rca.py       runner: one incident -> Markdown RCA
run_burn_alerts.py  runner: burn-rate alerts + remediation plans for the fleet
run_konnect_reliability.py  runner: regions, data layer, gateway/mesh, SLOs + Prometheus export
run_devex.py     runner: blocked-release investigation + context-standards adoption
devex_report.json  demo investigation + adoption report (written by run_devex.py)
ci_runs.json     demo CI run records (20 runs, synthetic)
services.json    demo fleet definitions (templates + reliability numbers)
Dockerfile       container image (non-root, HEALTHCHECK on /health)
k8s/             Deployment (3 replicas, probes, limits), Service, HPA
terraform/       AWS IaC: ECR, ECS cluster/service, IAM, logs, security group;
               workspaces.tf + environments/ for dev/staging/prod
tests/           157 pytest tests (platform, IaC, health endpoints, build analytics, RCA, burn alerts, multi-region, data layer, gateway/mesh, observability, release investigation, context standards)
```

## Honest limits

- The guardrails validate declared configs; they do not talk to a
  real deploy system, and the demo services are hand-written, not
  observed fleets.
- The safety score is a simple weighted model (40/30/20/10), not a
  calibrated reliability metric — it ranks services, it does not
  prove one is safe.
- The audit log is local SQLite, not a shared, tamper-proof record;
  it records what this platform ran, not what any team shipped.
- Alert routing is a static severity table, not a live paging
  integration; no alert is actually sent anywhere. Burn-rate
  alerting likewise evaluates hand-written demo windows, and
  remediation actions are dry-run plans: nothing is executed
  against a real cluster, deploy system, or cloud account, and the
  capacity projection assumes error rate grows in proportion to
  traffic, which is a simplification, not a forecast.
- No Kubernetes cluster, AWS account, or container runtime is
  contacted here; the manifests and Terraform are validated by
  tests that parse the real files (YAML for Kubernetes, HCL for
  Terraform — the HCL parses cleanly), not by applying them, and
  the service has never run on a real cluster.
- Spinnaker is not modelled or claimed: the guardrails, canary
  stages, and rollback policy are the platform's own Python
  implementation of the same ideas, not a Spinnaker deployment.
- The CI analytics run on 20 hand-written synthetic runs, not
  observed CI history; the retry-minutes and "minutes saved" figures
  are estimates built on stated assumptions (one test-stage retry
  per failed run, a 20% cut to the slowest stage), not measured
  savings. Flaky-test detection needs both passes and failures in
  the record, so a test that has only ever failed reads as broken.
- The health endpoint is a demo service; it does not serve real
  deployment traffic and the audit log stays local SQLite.
- The DevEx layer calls no LLM: the investigation classifies from
  keyword rules, and the "minutes saved" figure is an estimate on a
  stated 45-vs-10-minute assumption, not a measured saving. The
  context-standards check reads headings and names, not meaning — a
  file can score 100 while saying the wrong thing, and the adoption
  report covers three hand-written demo files, not a real fleet.
- The RCA demo incident is synthetic: no real incident, pager, or
  production outage is behind it, and the generated action items
  are examples of lasting fixes, not work that was done.
- The Konnect SRE layer runs on hand-written synthetic snapshots:
  no real AWS/GCP/Azure region, PostgreSQL/Redis/ClickHouse/Druid
  store, Kong Gateway route, mesh service, or Kafka stream is
  contacted, and the Prometheus export is a text rendering of
  demo numbers, not a live metrics pipeline. ArgoCD, Atlantis,
  Helm charts, Datadog, Thanos, and Kong Mesh are NOT claimed as
  production experience: the project models their checks in code
  only.

## Cloud service readiness (added Dec 10, 2026)

`deployment_guardrails/cloud_readiness.py` models the pre-deploy
review for a hybrid-cloud service: it validates the declared spec
(pinned non-`latest` image, at least 2 replicas for availability,
TCP/UDP port in range, `/health` endpoint, positive CPU/memory
limits, no plaintext-secret env vars), summarises latency samples
with nearest-rank p50/p95/p99 percentiles, and recommends a replica
count from measured utilisation against a 65% target (capped at 20).
`readiness_report` returns a JSON-serialisable verdict. Covered by
13 tests in `tests/test_cloud_readiness.py`; the full suite is 170
tests. Synthetic and local only — no cloud account is contacted.

## Configuration drift & secure delivery (added Dec 11, 2026)

`deployment_guardrails/drift_secure_delivery.py` models the DevOps
checks around a release: `detect_drift` diffs desired-state config
(as declared in infrastructure-as-code / environment config) against
observed state and reports added, removed, and changed keys by dotted
path, never echoing secret-bearing values; `scan_secrets` flags likely
secrets in pipeline/config text (cloud access keys, private-key
headers, token/password assignments) with masked excerpts and
placeholder exemptions; `check_branch_protection` validates
merge-request controls (protected branch, required approvals,
code-owner review, required CI status checks, no force-push, stale
approvals dismissed); `delivery_gate` combines all three into one
pass/block verdict, with drift passable only under a recorded waiver.
Covered by 10 tests in `tests/test_drift_secure_delivery.py`; the full
suite is 180 tests. Synthetic and local only — no cloud account, Git
host, or secrets manager is contacted.

## Agent-change guardrails, sandboxes & consent gate (added Dec 12, 2026)

For a platform role where AI coding agents write most of the code and
review/testing/deployment become the bottleneck
(`deployment_guardrails/agent_guardrails.py`, 17 tests; 197 total):

- **Merge guardrails for agent changes** — `evaluate_change` checks
  diff-size budget, protected paths (Terraform/infra/auth/child-data/
  CI workflows need a named human approver), tests shipping with
  source changes, secret-shaped strings in the diff, green CI, and
  no agent self-approval; every failure is listed at once.
- **Sandbox pool** — short-lived isolated sessions so engineers and
  agents run many worktrees in parallel, with per-owner quota, TTL
  expiry and deterministic reaping.
- **Consent gate** — deny-by-default access to child session data:
  allowed only when a parent consent record covers the purpose,
  revocation blocks later access, and every decision is audited.

## Cloud operations checks (added Dec 16, 2026)

`deployment_guardrails/cloud_ops.py` models cloud-operations guardrails
for an IaC/cloud-ops role: `validate_iac_template` checks pinned
provider/module versions, remote-state locking, plan approval before
apply, no default public exposure, encryption at rest, required tags
(owner/environment/cost_center) and at least 2 replicas in prod;
`patch_compliance` flags instances past a 30-day patch window;
`capacity_check` classifies peak utilization (warn 70%, critical 85%)
with a next action; `monitoring_coverage` requires CPU, memory,
error-rate, p95-latency and disk signals plus an alert owner and
runbook; `incident_triage` routes impact signals to P1-P4 severity and
response targets; `change_risk` scores planned changes (prod,
networking/IAM, missing rollback) and gates approval. Covered by 14
tests in `tests/test_cloud_ops.py`; the full suite is 211 tests.
Synthetic and local only — no AWS/Azure/GCP account or monitoring
vendor is contacted, and no cloud certification is claimed.

## Release governance: GitHub Actions, strategies & parity (added Dec 19, 2026)

`deployment_guardrails/release_governance.py` models the release
lifecycle guardrails for a Cloud/DevOps software-engineer role
(Java services on cloud, GitHub Actions CI/CD, Terraform,
blue/green-canary-rolling releases, AI agents in incident triage):

- **Workflow policy** — `validate_workflow` requires actions pinned
  to full commit SHAs, declared least-privilege permissions (no
  `write-all`, write scopes only in deploy jobs), required status
  checks (build, test, security-scan), environment protection with
  required reviewers, and OIDC federation instead of long-lived
  cloud secrets.
- **Deployment strategies** — `validate_strategy` checks blue/green
  (smoke tests on green, keep blue 30+ minutes), canary (start at
  5% or less, strictly increasing stages to 100%, 10+ minute bake),
  and rolling (max_unavailable 25% or less, 3+ replicas); every
  strategy needs an automated health gate and auto-rollback.
- **Environment parity** — `environment_parity` flags drift between
  lower environments and production on image tag, replicas, CPU,
  memory, config version, and feature flags.
- **Readiness gate** — `deployment_readiness` returns GO/NO_GO with
  every blocker listed: change ticket, rollback plan, open P1s,
  error budget, runbook, dashboards.
- **AI-agent triage guardrail** — read-only investigation allowed,
  production changes need a named human approver, destructive
  actions denied outright for agents.

Covered by 13 tests in `tests/test_release_governance.py`; the full
suite is 224 tests. Synthetic and local only — no GitHub, Azure,
AWS, or GCP account is contacted, and no production GitHub
Enterprise governance experience is claimed.
