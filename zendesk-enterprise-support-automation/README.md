# Zendesk Enterprise Support Automation

A portfolio project for the **GitLab — Enterprise Applications Engineer, Zendesk**
role (Greenhouse 8961167002): the internal platform a Support organisation runs
on. It models the full lifecycle the JD describes — build it, ship it, own it —
for the custom applications GitLab Support relies on, centred on Zendesk.

**All data is synthetic and local.** No real Zendesk instance, customers, tickets,
or employees are involved. No network calls are made: the integration adapters
are deterministic stand-ins that record what *would* be sent, so every
behaviour is testable offline. A real deployment swaps an adapter for one that
speaks the vendor API behind the same interface. Python standard library only
(pytest is the only dev dependency).

## What it does

- **Ticket intake and lifecycle** (`support_automation/tickets.py`) — validated
  intake (required fields, email, priority, channel), a guarded status machine
  (closed is terminal; solved can reopen), sequential ids, per-ticket history.
- **Routing** (`support_automation/routing.py`) — data-driven routing rules by
  product area and priority, skill and language matching, least-loaded eligible
  agent assignment, capacity limits, queue-depth / wait-time escalation, and
  triage fallback when no rule matches.
- **SLA engine** (`support_automation/sla.py`) — first-response and resolution
  targets per priority, measured in *business* minutes (Mon–Fri 09:00–17:00
  America/New_York, US federal holidays excluded), breach detection, and the
  next business-hours start.
- **Request forms and approvals** (`support_automation/forms.py`) — versioned
  forms with typed field validation (email, choice, number); access requests
  open a manager approval that must be decided exactly once before the ticket
  becomes actionable.
- **Integrations** (`support_automation/integrations.py`) — one hub wiring a
  ticket event to Zendesk, Snowflake, Salesforce, Slack, GitLab, and a
  Claude-shaped summariser (deterministic extractive stand-in; a model-backed
  summariser plugs into the same signature). Every call lands in a shared
  outbox, so tests assert exactly what was synced, notified, or linked.
  Urgent tickets page `#support-urgent` on Slack automatically.
- **Employee lifecycle** (`support_automation/lifecycle.py`) — ordered
  provisioning and offboarding checklists with dependencies (account before
  seats, revokes before account disable), idempotent completion, and a clear
  blocked-step message naming the missing dependency.
- **Governance** (`support_automation/governance.py`) — append-only,
  hash-chained audit log (tampering or deletion breaks the chain and is
  detected), change records that must pass review and approval before
  implementation, and a workflow-standards check (owner, SLA policy, audit
  logging, steps).
- **AI-assisted troubleshooting** (`support_automation/ai_workflows.py`) —
  added Dec 6, 2026 for the Salesforce Software Engineer, Customer Centric
  Engineering role: a versioned shared prompt library (rendered per product
  area), log diagnosis that matches known-error signatures and returns a
  ranked fix with its KB article, and a transparent escalation score
  (priority + SLA breach + repeat count, escalating at 50). The "AI" is a
  deterministic rule-based stand-in — no real LLM is called — so every run
  is reproducible offline; a model-backed diagnosis plugs into the same
  interface.

## Run it

```bash
python3 run_demo.py
python3 -m pytest support_automation/tests -q
```

The demo walks one urgent billing ticket end to end: form intake, routing to
the least-loaded agent, SLA check, a provisioning checklist, solve, sync to
every downstream system, and an audit-chain verification.

## Honest limits

- Adapters are stand-ins: nothing here calls Zendesk, Snowflake, Salesforce,
  Slack, GitLab, or Claude, and no credentials exist in this project.
- The SLA calendar covers 2026 US federal holidays only.
- The summariser is extractive, not a model call.
- Routing rules, SLA policies, and holiday lists are demo data, not GitLab's.
