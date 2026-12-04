# Terraform Enterprise Platform Copilot

The platform side of the Fannie Mae Enterprise Platforms – Software
Engineering – Senior Associate role (Req JR3006): reusable Terraform
modules for AWS services, Sentinel-style governance guardrails, a
GenAI-powered developer copilot, and self-service provisioning with an
audit trail.

**All data is synthetic and local.** No Terraform binary is invoked, no
AWS account is contacted, and no real LLM is called — the copilot is a
deterministic, rule-based stand-in so every run is reproducible offline.
Nothing here is a claim about any real company's systems.

## What it does

- **Terraform module registry** (`platform_copilot/modules.py`) — five
  versioned, reusable modules (VPC, private S3 bucket, EKS cluster, RDS
  PostgreSQL, Lambda service) with safe enterprise defaults and typed
  inputs. `render_plan` turns a module + inputs into a plan dict, rejects
  unknown inputs, and merges the required governance tags.
- **Sentinel policy engine** (`platform_copilot/sentinel.py`) — six
  guardrails over every plan: required tags, approved regions, no public
  S3 access, encryption at rest, a monthly cost cap, and 7-day minimum
  backup retention. A plan applies only when every policy passes.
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
decisions land in the audit log.

## Honest limits

- Plans are plain dicts, not real Terraform plans; no `terraform` binary
  or AWS provider is involved and nothing is actually provisioned.
- The copilot matches requests by keywords and templates, not by a real
  LLM — it does not do RAG over a vector database, LangChain, LangGraph,
  or OpenAI Agents, and it cannot answer questions outside the registry.
- Cost figures are fixed per-module estimates, not live AWS pricing.
- State and the audit log live in memory for one process run.
- Demonstrated on five modules and six policies, not at enterprise scale.
