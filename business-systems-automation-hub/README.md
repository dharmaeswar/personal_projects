# Business Systems Automation Hub

## Update for Built Technologies — Software Engineer I, Internal Tooling 4761399005 (Dec 21, 2026)

Internal implementation-ops layer (`bizhub/implementation_ops.py`, 10 tests in
`tests/test_implementation_ops.py`; full suite 142 passed): guarded onboarding
workflow automation (INTAKE -> CONFIGURE -> INTEGRATE -> TRAIN -> LIVE, with
block/resume and no stage skipping), time-to-value and at-risk metrics against
per-customer target days, adoption measurement (active tool users, automated
tasks, manual hours saved), idempotent API-integration sync with retry and
dead-letter handling instead of silent drops, and an allow-listed agent-tool
gate where read tools run freely and write tools need human approval.
Run: `python -m bizhub.implementation_ops`. All data synthetic/local; no Built
system, lender, borrower, or construction-finance data is involved or claimed,
and no TypeScript/Next.js/React code is claimed — this layer is Python.

## Update for Marathon Petroleum — Business Systems Analyst 00025608 (Dec 16, 2026)

Finance / Middle Office BSA layer (`bizhub/finance_middle_office.py`, 5 tests in
`tests/test_finance_middle_office.py`): requirements traceability with UAT
test-case coverage and gap flags, cost-benefit/ROI/payback analysis for system
enhancements, incident/change/problem workflow across SDLC stages with guarded
transitions and audit history, and business-process cycle-time measurement
against target. All data synthetic/local; no Marathon system, ETRM product, or
real finance data is involved or claimed.


## Update for Oracle — Application Software Engineer 1, Req 351466 (Dec 11, 2026)

The Oracle posting is an entry-level application software role (Java /
Python / SQL, Bachelor's). A new enterprise-application layer
(`bizhub/enterprise_apps.py`, 13 tests in `tests/test_enterprise_apps.py`)
models that shape in Python over SQLite SQL:

- **Application records** across business modules (procurement, finance,
  HR, supply chain) with field validation and integer-cent amounts.
- **Guarded approval workflow** — DRAFT -> SUBMITTED -> APPROVED/REJECTED
  -> POSTED (plus CANCELLED), illegal moves rejected with 409, and
  segregation of duties: the approver must differ from the requester.
- **Idempotent submission** — replaying an idempotency key returns the
  original record instead of creating a duplicate.
- **SQL reporting** — filtered search plus a GROUP BY module/status
  aggregate (count and total amount), backed by a module/status index.
- **Append-only audit trail** and a REST-style `(method, path)` dispatch
  returning 201/400/403/404/409/422 instead of exceptions.

Honest limits: all data is synthetic and local. No Oracle system, Oracle
Database, or Oracle Applications product is involved or claimed; the SQL
here is SQLite, and the Java evidence lives in the sibling
`spring-boot-rest-banking-api` project.


## Update for Intuit — Software Engineer 2, Mid Market Verticals, Job ID 25427 (Dec 10, 2026)

The Intuit Enterprise Builders posting expands a financial platform into
mid-market industry verticals with AI and modern frameworks: hands-on
coding, design/code peer review, defect resolution through QA and
production, Agile/Scrum delivery, an object-oriented language (Java, C#,
Python, C++), SDLC, REST/SOAP web services, and unit testing / TDD. A new
verticals layer (`bizhub/verticals.py`, 11 tests in
`tests/test_verticals.py`) models that shape in Python:

- **Vertical templates** — construction, professional services, retail, and
  manufacturing, each declaring required profile fields, a chart-of-
  accounts seed, and the features switched on for that industry, so one
  core product expands by configuration instead of forks.
- **Validated, idempotent onboarding** — a company profile is checked
  against its template, missing fields are rejected by name, replaying an
  onboarding returns the original record, and moving a company to a
  different vertical is refused.
- **AI-style field mapping** — legacy field names are mapped onto template
  fields by a deterministic keyword mapper; unmapped fields and missing
  required fields are reported, never guessed silently. No model is
  called — this is the testable stand-in for an AI mapping assistant.
- **REST-style service boundary** — `(method, path) -> (status, payload)`
  dispatch for listing verticals, onboarding, field mapping, and company
  lookup, with 400/404/422 errors instead of exceptions.

Honest limits: all data is synthetic; no Intuit system, QuickBooks data, or
customer is involved, and no Java/C# code is claimed by this module — the
Java/Spring Boot evidence lives in the sibling `spring-boot-rest-banking-api`
and `mortgage-servicing-fullstack` projects. Full suite: 104 tests passing.

Role project for **Datadog — Senior Automation Engineer (R22528)**, New York, NY
(hybrid). The posting asks for production-grade integrations, automations,
agents, and internal apps across Workday, Greenhouse, NetSuite, and
Salesforce; multi-system workflows with defined data flows, error handling,
and scalability; agentic workflows, MCP servers, and LLM-integrated
solutions; platform standards for governance, observability, reliability,
and maintainability; build-vs-buy judgment; and compliance with GDPR, SOX,
SOC 2, and FedRAMP.

This project is that shape, in Python: a multi-system sync engine with
idempotency, retries, and a dead-letter queue; an MCP-style tool server; two
agentic workflows with human approval gates; explicit compliance gates; a
build-vs-buy scorer; and traced observability with a health summary.

**All data is synthetic and local.** No real Workday, Greenhouse, NetSuite,
or Salesforce instance is involved, no network calls are made, and no
credentials exist. The adapters are deterministic stand-ins that record what
*would* be sent, so every behaviour is testable offline. A real deployment
swaps an adapter for one that speaks the vendor API behind the same
interface. Python standard library only (pytest is the only dev dependency).

## Update for Home Depot — Software Engineer, Req 198670 (Dec 1, 2026)

The Home Depot posting is a Workday / HR-technology SRE role: Workday
integrations, Workday Extend, production support, observability, automation,
and Site Reliability Engineering practices. A new SRE layer
(`bizhub/sre.py`, 17 tests in `tests/test_sre.py`) was added for it:

- **Per-integration SLOs with error budgets** — target success rate over a
  run window, budget remaining, availability, and p95 latency.
- **Multi-window burn-rate alerting** — fast burn (10x over 1 hour) pages
  on-call; slower burn (2x over 6 hours) opens a ticket.
- **Incident triage** — SEV1/SEV2/SEV3 classification, runbooks per incident
  type (sync outage, duplicate delivery, stale data, auth failure,
  downstream timeout), lifecycle (detected → triaged → mitigating →
  resolved → closed), and SLA timers (30 / 120 / 1440 minutes).
- **Resilience / destructive checks** — run against the real sync engine:
  duplicate delivery is skipped with one write, a missing source record
  fails loudly into the dead-letter queue, an unknown flow is rejected
  before any write, and the engine stays healthy after a failure.
- **Change-management gate** — a change ships only with a reviewed config
  diff, a rollback plan naming a previous version, canary stages starting
  at 5% or less and ending at 100%, error budget left, and no open SEV1.
- **Reliability dashboard rollup** — per-flow SLO health, open incidents by
  severity, SLA breaches, and sync counters for dashboards and alerting.

Honest limits: this project does **not** claim Workday or Workday Extend
experience — the Workday adapter is a stand-in, and no real Workday API is
called. It also does not claim Prometheus, Grafana, or OpenTelemetry
production use; the observability here is in-process spans, counters, and
summaries that mirror those tools' shapes.

## What it does

- **Business-system adapters** (`bizhub/systems.py`) — Workday, Greenhouse,
  NetSuite, and Salesforce adapters behind one interface, with per-system
  validation (emails, stages, non-negative amounts) and an outbox recording
  every outbound call for audit and tests.
- **Sync engine** (`bizhub/sync.py`) — field-mapped flows (`hire_to_provision`,
  `invoice_to_revenue`, `employee_update_propagate`) with SHA idempotency
  keys (a second run of the same flow is skipped, not duplicated), up to 3
  retries, and a dead-letter queue for records that fail every retry.
- **Compliance gates** (`bizhub/compliance.py`) — GDPR (PII never leaves the
  Workday record), SOX (approver must differ from requester; only approver
  roles may approve), FedRAMP (US regions only), SOC 2 (every write needs an
  actor and a reason). A denial blocks the write and is audited.
- **MCP-style tool server** (`bizhub/mcp_server.py`) — seven schema-validated,
  traced tools (`systems.list`, `employee.get`, `candidate.get`,
  `invoice.get`, `sync.run_flow`, `sync.dead_letter`, `sync.audit`) that
  agents and internal apps call instead of touching systems directly.
- **Agentic workflows** (`bizhub/agents.py`) — onboarding (Greenhouse hire to
  Workday employee, gated on manager approval, then provisioned) and invoice
  triage (auto-approves under $10,000; routes larger invoices to a finance
  approver). No agent approves what policy reserves for a human.
- **Build vs. buy** (`bizhub/build_vs_buy.py`) — weighted scoring of build,
  configure, and buy on cost, time to value, fit, and risk, with the margin
  and a revisit note.
- **Observability** (`bizhub/observability.py`) — traced spans with latency and
  outcome plus counters and a health summary (spans, error rate, sync runs,
  retries, dead-lettered items, compliance denials, pending approvals).
- **SRE layer** (`bizhub/sre.py`, added Dec 1, 2026 for Home Depot Req 198670)
  — per-integration SLOs with error budgets, multi-window burn-rate
  alerting, incident triage with runbooks and SLA timers, resilience checks
  against the real sync engine, a change-management gate, and a reliability
  dashboard rollup.

## Run it

```bash
python -m pytest tests/ -q   # test suite
python run_demo.py            # end-to-end demo
```

## Demo output

Hire-to-provision provisions Jordan Lee as Workday employee `EC2001` after
manager approval; invoice `INV-3002` ($8,500) auto-approves while `INV-3001`
($42,000) routes to a finance approver; the invoice sync closes the matching
Salesforce opportunity as closed-won; build-vs-buy recommends configuring
for travel approvals; the health summary shows 0 failed spans and 0
dead-lettered records. The SRE demo then records a hire-to-provision SLO,
evaluates burn rate, opens and triages a sync-outage incident, runs the
four resilience checks, evaluates a change gate, and prints the reliability
dashboard rollup.

## Update for AT&T — Senior Data/AI Engineering, Req R-127780 (Dec 6, 2026)

The AT&T posting is an enterprise automation role: Power Automate Desktop
flows and Hosted Virtual Desktop environments, Power Platform tenant
governance (environments, DLP policies, deployment pipelines, RBAC,
on-premises gateways), Dataverse connectivity and Power BI monitoring,
and Copilot Studio chatbots. Five new modules model that surface in
standard-library Python over synthetic data (23 new tests in
`tests/test_att_automation.py`, 75 tests total):

- **Desktop flows** (`bizhub/desktop_flows.py`) — ordered launch/type/click/
  extract/condition steps over deterministic stand-in applications, 3
  retries per step, idempotent run keys, and an append-only run log. The
  seeded invoice flow extracts a $1,840.50 total from the billing portal
  and submits it when the amount matches.
- **Governance** (`bizhub/governance.py`) — environments with DLP policy
  checks (a flow using a blocked connector is rejected before it runs),
  RBAC roles (admin / maker / viewer) where only an admin may change DLP,
  deployment pipelines (dev → test → prod, admin approval for prod), and
  an on-premises gateway with health and DLP-aware routing.
- **Virtual desktops** (`bizhub/virtual_desktops.py`) — pool provisioning
  with machine registration, disk-space verdicts (OK / WARN / FULL), and
  packaging executables for version updates (SHA-256 checksum, test
  verdict) with a test install that checks free disk first.
- **Connectivity** (`bizhub/connectivity.py`) — a Dataverse-shaped table
  store (create/insert/query/update with column checks and an audit log)
  and a Power BI-shaped dashboard over a seeded 5-run table: 4 completed,
  1 failed, 80.0% success rate, 54.0 s average completed duration.
- **Copilot agents** (`bizhub/copilot_agents.py`) — rule-based chatbot
  intents (password reset, failed flow, access request, invoice status)
  with escalation to a human on unknown requests or when asked, plus an
  escalation-rate metric for the admin flow.

Honest limits: this models the *shape* of the AT&T platform work in local
Python. It does not call Power Automate, Power Platform, Dataverse,
Power BI, or Copilot Studio, does not drive a real desktop, and no real
tenant, gateway, or virtual desktop is involved. Dharma has not used
Power Automate Desktop, Power Platform, or HVD in a production role —
that stays a gap in the application package's NOTES.md, and the resume
does not claim those tools.

## Update for Salesforce — MTS, Software Engineer: ES & Finance Platform, Data and Innovations, JR360029 (Dec 9, 2026)

The Salesforce posting is for the internal ES (Employee Success) &
Finance Platform: the data layer that joins Workday people data with
NetSuite finance data, validates it before close, and serves it to
downstream consumers. A new finance-data layer (`bizhub/finance_data.py`,
18 tests in `tests/test_finance_data.py`, 93 tests total) was added for it:

- **Journal validation** — each line needs exactly one positive side
  (debit or credit), a known chart-of-accounts code, and an open fiscal
  period; a journal whose lines do not balance is quarantined as a whole.
  Invalid lines are quarantined with reasons, never posted silently.
- **Trial balance** — per-account debit/credit totals from validated
  journals, with a balance check and variance flags against the prior
  period (moves over $1,000 and 5% are flagged for human review).
- **Duplicate detection** — the same journal id posted twice, or two
  lines with identical content, are flagged before close.
- **Feed freshness SLAs** — each finance feed carries an age-vs-SLA
  verdict; a stale feed blocks the close instead of feeding it old
  numbers.
- **Cost-centre allocation** — a Workday cost-centre change propagates to
  finance allocations under the SOX segregation-of-duties gate (approver
  must differ from requester); a denied allocation is returned, not
  written.
- **Close-readiness rollup** — one summary for the dashboard: journals
  valid/quarantined, trial balance balanced, stale feeds, denied
  allocations, and whether the close is ready.

Honest limits: this models the shape of an ES & Finance data platform in
local Python over synthetic data. It does not call Workday, NetSuite, or
any Salesforce system, and no real employee or financial data is involved.
Dharma has not worked on Salesforce's internal ES & Finance Platform —
that stays a gap in the application package's NOTES.md, and the resume
does not claim it.

## Benefits enrollment update (Dec 14, 2026 — Unum Software Engineer I, req 836885)

`bizhub/benefits_enrollment.py` models application development, API
integration, and automation for a benefits-enrollment workflow in Python +
SQLite SQL: validated enrollment records (plan, integer-cent premium),
idempotent submission, a guarded DRAFT -> SUBMITTED -> APPROVED -> ENROLLED
workflow with illegal moves rejected as 409, SQL GROUP BY reporting, an
append-only audit trail, and a REST-style dispatch. Honest scope: synthetic
local data only — this module is Python/SQL evidence for the application
shape; it does not claim C#/.NET, AWS, Unum, or Colonial Life experience.
Covered by 10 tests in `tests/test_benefits_enrollment.py`.


## Business Escrow Services module
Escrow transaction lifecycle, control checks, observability events, recovery plans, quality gates and flow measures in `bizhub/escrow_services.py` with tests in `tests/test_escrow_services.py` (synthetic data).
