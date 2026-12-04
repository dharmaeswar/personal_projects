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
