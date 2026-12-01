# Business Systems Automation Hub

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
dead-lettered records.
