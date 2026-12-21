# Multi-Account IAM Access Platform

A portfolio project for a platform-access / cloud-identity role
(Twilio's Platform Access team style). It models the identity and
access platform engineers use to work in the cloud: federation,
just-in-time (JIT) access, account vending, and the guardrails around
them, across a multi-account AWS organization — with Terraform as the
single infrastructure-as-code source of truth.

**All data is synthetic and local.** No real AWS account, cluster, or
IdP is contacted, and nothing here is a claim about any real company's
systems.

## What it does

- **Account vending** (`iam_platform/org.py`) — an Organizations tree
  (Root, Security, Workloads-Prod, Workloads-Dev, Sandbox) with four
  demo accounts. `vend_account` creates an account inside an OU with
  the default guardrails (`require-mfa`, `cloudtrail-enabled`,
  `no-public-s3`, `guardduty-enabled`) applied, and rejects unknown
  OUs, duplicate names, and bad emails. `guardrail_gaps` flags drift:
  the demo `prod-comms` account is missing `guardduty-enabled`.
- **Policy evaluation** (`iam_platform/policies.py`) — SCPs, permission
  boundaries, and identity policies evaluated in AWS order: an explicit
  Deny anywhere wins; the action must then be allowed by the SCP
  ceiling, the permission boundary, and the identity policy. Wildcard
  actions/resources and condition keys are supported. Demo result:
  `s3:GetObject` allowed, `iam:CreateUser` denied by the SCP,
  `ec2:RunInstances` denied by the boundary. `least_privilege_score`
  reports granted-vs-used actions per account (demo: prod-comms 33.3,
  2 of 3 actions unused).
- **Just-in-time access** (`iam_platform/jit.py`) — requests carry a
  reason and a 1–480 minute duration; approval requires a different
  approver (separation of duties); grants expire automatically and
  `sweep_expired` moves them to expired. No grant is ever standing:
  `standing_access_count` is 0 by construction.
- **Federation** (`iam_platform/federation.py`) — SAML/OIDC assertions
  are checked for a trusted IdP, matching issuer and audience, a live
  expiry, and the groups the role trust policy requires, before
  temporary credentials are issued (capped at the trust policy's max
  session, 60 minutes). A minimal SCIM directory provisions, regroups,
  and deprovisions users.
- **EKS access** (`iam_platform/eks_access.py`) — access entries bind a
  principal to access policies and namespaces per cluster, with
  cluster-admin detection; IRSA associations bind a service account
  to an IAM role.
- **Audit log** (`iam_platform/audit.py`) — every decision lands in
  SQLite, queryable by actor, with per-decision counts.
- **Terraform generation** (`iam_platform/terraform_gen.py`) — renders
  reusable modules for an IAM role with a permission boundary, an IAM
  Identity Center permission-set assignment (1-hour sessions), and an
  Organizations SCP. The generated files land in `terraform/`.
- **Reports** (`iam_platform/report.py`) — per-account least-privilege
  scores and an access-drift report (expired grants swept, guardrail
  gaps, standing access, audit decision counts).
- **Distributed authorization decisions** (`iam_platform/authz_scale.py`,
  CrowdStrike Auth update, Dec 9, 2026) — a sharded decision service for
  the 1+ trillion decisions/day shape of the role: a consistent-hash ring
  (64 virtual nodes per shard) places each authorization tuple on a
  primary shard with a replica on the next shard; checks go through a
  TTL decision cache first, then the owning shard, and deny by default
  when no tuple exists; `check_batch` groups requests by shard so one
  round trip per shard answers the batch; every decision lands in a
  partitioned, append-only decision log for audit and replay; `add_shard`
  rebalances tuples onto the new shard and checks keep passing
  afterwards. Demo: 30 seeded tuples, 4 checks, 1 cache hit, 4 logged
  decisions, rebalance moves 10 tuples.
- **Product permissions service** (`iam_platform/permissions.py`,
  Procore UIAM Permissions update, Dec 15, 2026) — permission
  templates (named resource/action grant bundles), idempotent
  assignment and bulk assignment with per-user partial-failure
  reporting, revoke that rebuilds effective grants from remaining
  templates so no stale grant survives, and a default-deny
  authorization check backed by SQLite with a composite index on the
  (user, project, resource, action) hot path — `explain_check`
  exposes the query plan so a missing index is visible. Every check
  emits a structured log line, a trace span, and allow/deny counters.
  Also stale feature-flag detection (old + idle) and flaky-test
  detection that excludes consistently failing tests. Demo: bulk
  assign of 4 inputs yields 2 assigned, 1 already-assigned, 1 failed;
  3 checks give 1 allow / 2 deny on an indexed plan.

## How it differs from the sibling projects in this repo

- `deployment-guardrails-platform` gates **deployments** against
  policy (health checks, canary, rollback, freeze windows) and scores
  fleet safety. This project gates **access** (who can do what, in
  which account, for how long) and never touches deployments.
- `agentic-devops-access-gateway` issues scoped capability tokens so
  **agents** can act on remote servers. This project is the
  **human-engineer** access platform: AWS Organizations, IAM Identity
  Center, SAML/OIDC federation, and Terraform-managed IAM.

- **Identity migration register** (`iam_platform/identity_migration.py`,
  BNSF Cybersecurity Engineer I/II Identity update, Dec 21, 2026) —
  legacy junction inventory, Entra-style app registration, gateway
  config generation for apps that cannot change yet (strips inbound
  identity headers), validation/failover/backup-restore test recording
  gating cutover, and phishing-resistant MFA (passkey/YubiKey)
  enrollment that must exist before legacy tokens retire.

## Run it

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
python run_platform.py
.venv/bin/python -m pytest -q
```

Demo run: vends `prod-messaging` (account 100000000005), approves 2
JIT grants, federates one session, adds 1 EKS access entry and 1 IRSA
association, writes 2 audit events, generates 3 Terraform files, and
runs the sharded authz service (30 tuples, 4 checks, 1 cache hit, 4
logged decisions, rebalance moves 10 tuples to the new shard).

## Tests

103 pytest tests pass: org vending and drift (8), policy evaluation and
least-privilege scoring (12), JIT lifecycle (10), federation and SCIM
(9), Terraform generation (3), EKS access entries and IRSA (6), audit
log and reports (3), distributed authorization decisions (16), OAuth
(12), product permissions service (15), identity migration register (9).

## Honest limits

Single-process, in-memory model: no real AWS account, IdP, or cluster
is contacted; the Terraform is validated by tests that parse the
generated text, not by applying it; the demo org, accounts, grants,
and audit events are hand-written synthetic data, not observed access
history. Written in Python; the postings also name Go and Ruby on
Rails, which Dharma does not claim. The permissions module uses
SQLite locally in place of a production relational database and
models, but is not, a production authorization service. The distributed-decision module is a single-process
model of sharding, caching, and partitioned logging with deterministic
simulated latencies — not a production authz service at trillion-decision
scale. No dedicated platform-access team role is in the job
record — the project models that work; the resume does not claim
otherwise.
