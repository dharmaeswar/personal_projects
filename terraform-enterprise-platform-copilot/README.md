# Terraform Enterprise Platform Copilot

The platform side of the Fannie Mae Enterprise Platforms – Software
Engineering – Senior Associate role (Req JR3006): reusable Terraform
modules for AWS services, Sentinel-style governance guardrails, a
GenAI-powered developer copilot, and self-service provisioning with an
audit trail. Updated Dec 4, 2026 for the Piper Sandler DevOps Engineer
role (Req R-100810): the registry is now multi-cloud — an Azure virtual
network module and a Datadog monitor module join the five AWS modules,
and a seventh policy requires every monitor to page someone.

**All data is synthetic and local.** No Terraform binary is invoked, no
AWS or Azure account is contacted, no Datadog account is contacted, and
no real LLM is called — the copilot is a deterministic, rule-based
stand-in so every run is reproducible offline. Nothing here is a claim
about any real company's systems.

## What it does

- **Terraform module registry** (`platform_copilot/modules.py`) — seven
  versioned, reusable modules (VPC, private S3 bucket, EKS cluster, RDS
  PostgreSQL, Lambda service, Azure virtual network, Datadog monitor)
  with safe enterprise defaults and typed inputs. `render_plan` turns a
  module + inputs into a plan dict, rejects unknown inputs, and merges
  the required governance tags. Plans now carry a `cloud` field
  (`aws`, `azure` or `datadog`) so one platform models multi-cloud
  infrastructure; AWS plans keep their `aws_services` key.
- **Sentinel policy engine** (`platform_copilot/sentinel.py`) — seven
  guardrails over every plan: required tags, approved regions (AWS and
  Azure regions), no public S3 access, encryption at rest, a monthly
  cost cap, 7-day minimum backup retention, and a monitor-notification
  rule that blocks a Datadog monitor with no notify channel. A plan
  applies only when every policy passes.
- **GenAI developer copilot** (`platform_copilot/copilot.py`) — retrieves
  the matching module from a natural-language request, drafts the
  Terraform module call as HCL, explains a plan in plain words, and
  suggests a fix for each policy violation.
- **Self-service provisioning** (`platform_copilot/provision.py`) — a
  request flows plan → policy check → apply (simulated) or block, with
  state per request and an append-only audit log of every decision.
- **Pre-deploy validation** (`platform_copilot/validation.py`) — added
  Dec 6, 2026 for the Salesforce Software Engineering MTS, Public Cloud
  role: before a plan ships to AWS, GCP, Azure or Alibaba it is checked
  against the rules that keep a large distributed system up — known,
  versioned modules only, an allowed region, at least 3 nodes and 2
  replicas, a health check, a rollback plan, and multi-region coverage
  for critical services. Any blocking failure stops the deploy; a
  single-module plan is a non-blocking warning.

## Azure track (added Dec 5, 2026, for a Senior DevOps Engineer role on Azure)

The same registry/policy/provisioning pattern, now for Azure:

- **Azure module registry** (`platform_copilot/azure_modules.py`) — eight
  versioned modules with safe defaults: AKS cluster (workload identity,
  network policy, private cluster), Key Vault (RBAC authorization, purge
  protection, private endpoint), Service Bus, Storage account (TLS 1.2
  minimum, no public blob access), Redis cache (TLS-only), Container
  Registry (admin user disabled, content trust on), Azure Monitor
  (Log Analytics, Application Insights, alert rules and a 99.9% SLO),
  and App Service PaaS (.NET runtime, staging slot, health check,
  always-on, private endpoint, TLS 1.2 minimum).
- **Azure policy engine** (`platform_copilot/azure_policies.py`) — nine
  guardrails: required tags, approved locations, private endpoints for
  sensitive data tiers, AKS identity and networking, Key Vault hardening,
  TLS-only access, registry trust, cost cap, and monitor alerts with an
  SLO floor. A clean AKS plan passes; a Key Vault without purge
  protection is blocked.
- **CI/CD pipeline** (`platform_copilot/ci.py`) — renders the GitHub
  Actions workflow that is the enforced route to release: Terraform
  fmt/validate/plan, policy checks, secret scanning, container scanning,
  SBOM generation, unit tests, then a Kustomize build of the dev and
  test overlays. `validate_workflow` reports any missing required check.
  The same module renders the AKS Deployment (readiness/liveness
  probes, resource limits, Secrets Store CSI mount from Key Vault),
  NetworkPolicy (ingress only from the ingress controller), PodDisruptionBudget,
  and the per-environment Kustomize overlay (image tag + replica count).

## DevSecOps layer (added Dec 7, 2026, for the Marathon Petroleum DevSecOps Engineer role, Req 00025499)

The platform side of a DevSecOps team — the reusable pipelines, the AI
developer tooling, and the MCP integrations the job description names:

- **Reusable pipeline templates** (`platform_copilot/github_actions.py`)
  — three paved-road GitHub Actions templates (`python-service`,
  `terraform-platform`, `container-service`). Every template runs the
  same six stages in order — build, test, secret scan, container scan,
  SBOM, deploy — and `validate_pipeline` reports any missing gate.
  Prod deploys render with a manual-approval environment, and
  `promotion_path` steps a service through dev → test → staging → prod.
- **Copilot administration** (`platform_copilot/copilot_admin.py`) —
  per-team feature policies (code suggestions, chat, CLI, code review,
  agents), an approved-model allow-list, paid-seat assignment and
  revocation, and usage tracking with an acceptance rate (demo: 200
  suggestions, 90 accepted, 45.0% acceptance, 1 active seat).
- **MCP registry** (`platform_copilot/mcp_registry.py`) — approved MCP
  servers with their tools and transports (`stdio`, `http` only). Every
  tool call is checked against the registry: unknown servers and
  unregistered tools are denied, and every decision lands in an audit
  log with a denied-calls view.

## Abbott update (added Dec 8, 2026, for the Abbott Cloud and DevOps Engineer II — Medical Devices role, Req 31162032-1)

The Azure track now covers the two things that role centers on — Azure
PaaS and Azure DevOps pipelines:

- **Azure App Service module** (`platform_copilot/azure_modules.py`) —
  an eighth Azure module: a PaaS plan for .NET apps with a staging
  deployment slot for blue/green releases, a `/health` check, always-on,
  a private endpoint and TLS 1.2 minimum. A clean App Service plan
  passes all nine Azure policies.
- **Azure DevOps pipelines** (`platform_copilot/azure_devops.py`) —
  renders an `azure-pipelines.yml` for an on-premises agent pool: build
  and test the app, run `terraform plan`, deploy to the dev App Service
  slot, then deploy to prod only after a manual approval gate and a
  staging-to-production slot swap. Seven deployment targets are modeled
  (`.NET`, Angular, Power BI, Oracle Cloud, Azure App Service, Microsoft
  Fabric, container service), each with its own build steps.
  `validate_azure_devops_pipeline` reports unknown targets, unknown
  stages, a prod deploy without an approval gate, and a prod deploy
  with no prior dev deploy.
- **Ansible playbooks** (same module) — renders a playbook that prepares
  on-premises hosts for Azure DevOps: install and configure the build
  agent, install .NET/Node runtimes, open firewall ports, restart the
  agent service. Unknown host groups and tasks raise instead of
  rendering a playbook that would fail on the first host.

This project does **not** claim production Azure DevOps, Azure PaaS
administration, or Ansible production use — the pipeline and playbook
are local models of the same patterns, rendered as text and checked by
tests, and the README says so wherever the mapping is made.

## Run it

```bash
python -m pytest tests/ -q
python run_demo.py
```

## Demo results

Drafting "I need a private S3 bucket for team data" produces a call to the
`s3-private-bucket` module (v2.7.1) with public access blocked and
versioning on. A clean VPC request applies; a public S3 request is
blocked by the `no-public-access` policy with a fix suggestion; both
decisions land in the audit log. The multi-cloud demo drafts an
`azure-vnet` module call (v1.3.0) and applies it in `eastus`; a
`datadog-monitor` on `error.rate` with a PagerDuty channel applies, while
the same monitor with an empty notify channel is blocked by the
`monitor-notification` policy.

On the Azure track, a clean AKS plan passes all nine policies, a
Key Vault plan with purge protection off is blocked with one violation,
and the rendered GitHub Actions workflow contains every required check
with zero missing.

On the Abbott update, a clean App Service plan passes all nine Azure
policies; the Azure DevOps pipeline for `clinical-trials-web` renders
all five stages in order with a manual approval gate before prod, and
the Ansible playbook prepares the on-premises build agents.

On the DevSecOps layer, all three pipeline templates pass validation
with no missing stage; a `python-service` pipeline for `billing-api`
renders with every gate and a test target environment. Copilot admin
tracks one active seat on the payments team with a 45.0% suggestion
acceptance rate, and the MCP registry allows an approved `search_docs`
call while denying an unregistered `delete_everything` tool.

## Honest limits

- Plans are plain dicts, not real Terraform plans; no `terraform` binary
  or AWS/Azure provider is involved and nothing is actually provisioned.
- The Azure and Datadog modules model the shape of those resources; no
  real Azure subscription or Datadog account is contacted, and no
  production multi-cloud platform experience is claimed.
- The copilot matches requests by keywords and templates, not by a real
  LLM — it does not do RAG over a vector database, LangChain, LangGraph,
  or OpenAI Agents, and it cannot answer questions outside the registry.
- Cost figures are fixed per-module estimates, not live cloud pricing.
- State and the audit log live in memory for one process run.
- Demonstrated on seven modules and seven policies, not at enterprise scale.

## AWS container resilience (added Dec 16, 2026, for Fannie Mae Senior Cloud Engineer (AWS), Req JR3060)

`platform_copilot/cloud_resilience.py` models the engineering logic
of that role over plain data structures — no AWS/ECS/EKS/Lambda/SNS
API is called and no production AWS administration is claimed:

- **ECS/Fargate service validation** — valid Fargate cpu/memory
  sizing, at least 2 Availability Zones, desired count >= 2,
  minimum-healthy floor, deployment circuit breaker with rollback,
  health check, log group, encryption at rest, and a least-privilege
  task-role policy with no wildcard actions/resources.
- **Capacity right-sizing** — from CPU/memory utilization KPI
  samples, recommends a task count that lands the binding resource
  at a 65% target utilization, never below the 2-task HA floor.
- **Failover planning** — on AZ loss, redistributes tasks evenly
  across surviving AZs, checks the minimum-healthy floor, and
  lists the recovery steps; an unknown AZ is rejected.
- **KPI report** — request volume, error rate vs error budget,
  worst p95 latency.
- **SOP rendering** — drafts the standard-operating-procedure stub
  (failover, capacity review, validation verdict) from the same
  spec the validators check, so docs cannot drift from config.

Covered by `tests/test_cloud_resilience.py` (11 tests).
