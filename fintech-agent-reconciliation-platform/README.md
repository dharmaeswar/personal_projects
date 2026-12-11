# Fintech Agent Reconciliation Platform

MCP-server-shaped finance agents in the shape of the Twitch SWE II,
Fintech role: Bedrock-style agents that automate Finance work —
reconciliations, reporting, variance analysis, and payouts — behind MCP
servers with OAuth 2.0 / OIDC scopes, guardrails, human-in-the-loop
approvals, evaluation, and auditability, on AWS-native infrastructure.

## Finance AI layer (added Nov 2026 for the Veeam Finance AI Engineer role)

A Finance Transformation Office layer on top of the same platform:
a close agent that runs a month-end close cycle end to end — fetch
invoices from Finance systems, consolidate entities, reconcile the
ledger, compute ARR / billings / forecast variance, work a close
checklist, and evaluate the close report against golden cases before
marking the close ready — with the production shapes the role names:

- **Close, consolidation, ARR, billings** (`finance_close.py`):
  dependency-ordered close checklist, multi-entity consolidation
  with FX conversion, ARR roll-forward with net revenue retention,
  billings vs revenue (deferred-revenue change), forecast variance
  with a flag threshold.
- **Advanced SQL** (`finance_sql.py`): real SQLite queries using
  CTEs, window functions (running totals, LAG growth, RANK) and
  complex joins over revenue, billings and close data — the same
  shapes a Databricks SQL warehouse would run.
- **Databricks-shaped jobs** (`databricks_jobs.py`): jobs as task
  DAGs with retries on transient failures, data-quality checks
  (row-count floors, null-rate ceilings, freshness limits), and a
  run history. No live Databricks connection.
- **REST APIs + OAuth** (`finance_api.py`): a client with token
  fetch/refresh, cursor pagination, 429 back-off honouring
  Retry-After, and idempotency keys, against a fake in-memory ERP
  transport. No real API is called.
- **AI evaluation framework** (`eval_framework.py`): golden
  datasets, a deterministic rubric judge (accuracy, grounding,
  completeness), ungrounded-number detection, and a regression gate
  that fails a run when any score drops below its baseline.
- **Observability** (`observability.py`): structured JSON logging
  with trace/span ids, tracing (spans with durations), and AI cost
  tracking (tokens × stated price per 1k).
- **Close agent** (`close_agent.py`): multi-step orchestration with
  a traced step list, human approval for journal entries above
  $10,000, and a close that is only "ready" when the golden-case
  evaluation passes.

## What it models (from the Twitch Fintech posting)

- **Agentic AI systems**: an agent plans Finance workflows and calls
  tools through an MCP server — reconcile, variance report, payout
  create — with Bedrock-style orchestration (plan, call, check, act).
- **MCP servers**: a tool registry with per-tool OAuth 2.0 scopes
  (`finance:read`, `finance:payout`, `finance:approve`); unknown tools
  and missing scopes are denied, and arguments are guardrail-scanned
  (payout amount limits, PII redaction).
- **Finance workflows**: ledger-to-bank reconciliation (exact,
  amount+date, reference matching; breaks reported), variance analysis
  vs budget with flag thresholds, and idempotent payouts — replays
  never pay twice, and payouts above $10,000 wait for human approval.
- **Safety and trust**: guardrails on every tool call, human-in-the-loop
  approvals, golden-case evaluation (hallucination check: reported
  numbers come from the reconciler, never guessed), and a hash-chained
  audit trail.
- **AWS-native shape**: Lambda-shaped handlers, DynamoDB-shaped stores,
  SQS-shaped queues in the sibling platform modules; CloudWatch-shaped
  metrics (counters, p95 latencies) here.

## Commerce Memberships extension (added Nov 27, 2026 for the Amazon SDE I, Commerce — Twitch role)

The Memberships team behind channel Subscriptions, Gifting, and Turbo
(`fintech_agents/memberships.py`, `run_memberships_demo.py`):

- **Plans at Twitch list prices:** Tier 1 $4.99, Tier 2 $9.99, Tier 3 $24.99, Turbo $8.99/month.
- **Lifecycle:** subscribe, monthly renewal, cancel at period end (paid period kept, no further charges), tier change with proration (upgrade charges the price difference for days left; downgrade records a credit).
- **Gifting:** gift N subscriptions to a channel's community, named or anonymous; gifted subs are unclaimed until a viewer takes one.
- **Idempotency:** every charge carries an idempotency key; a retried subscribe, renewal, or tier change returns the original charge and never double-charges or advances a period twice.
- **Creator payouts:** monthly settled subscription revenue per channel, split by revenue share (default 50% creator / 50% platform, 60% for Plus partners), emitted as ledger entries and reconciled against bank payout lines with the platform Reconciler — a payout that never reaches the bank shows up as an unmatched break.

## Finance Operations extension (added Dec 8, 2026 for the Vercel Senior Finance Engineer role)

The Finance Operations platform steps the JD names, built as agents and
automations over the same ledger, MCP, and close-agent base
(`fintech_agents/invoice_po_matching.py`,
`fintech_agents/payroll_anomaly.py`, `run_finance_ops_demo.py`):

- **Invoice-to-PO three-way matching:** each invoice is matched against
  its purchase order and goods receipts — price within a 2% / $500
  tolerance, invoiced quantity within received quantity, vendor and PO
  status checked. Breaks (price variance, missing receipt, missing PO,
  unknown SKU, vendor mismatch, closed PO) carry the exact reason and go
  to a human; matched invoices under $10,000 are auto-payable, larger
  ones still need approval.
- **Payroll anomaly checks:** each pay record is checked against the
  prior period and the roster — duplicate payment in a period, negative
  net pay, gross move over 25%, overtime over 40% of hours or 20+ hours
  above the prior period, a terminated employee still paid, missing bank
  account. Held records (duplicate, negative net, terminated, missing
  bank) block the run; review flags are listed with the rule that
  caught them.
- **Controls shape:** the same human-in-the-loop and approval-threshold
  pattern as the close agent — automation proposes, a named human
  approves anything over threshold or any break, and every decision is
  traceable to the rule and the numbers that produced it.

## Layout

- `fintech_agents/invoice_po_matching.py` — invoice-to-PO three-way matching, tolerances, approval routing
- `fintech_agents/payroll_anomaly.py` — payroll anomaly checks vs prior period and roster
- `fintech_agents/memberships.py` — subscription plans, lifecycle, gifting, proration, idempotent charges, creator payouts
- `fintech_agents/ledger.py` — ledger entries, bank lines, reconciler, variance
- `fintech_agents/mcp.py` — MCP server: tools, OAuth 2.0 scopes, guardrails
- `fintech_agents/agent.py` — FinanceAgent: workflows, approvals, evaluation
- `fintech_agents/observability.py` — metrics + hash-chained audit log; structured logging, tracing, AI cost tracking
- `fintech_agents/finance_close.py` — close checklist, consolidation, ARR, billings, forecast variance
- `fintech_agents/finance_sql.py` — advanced SQL (CTEs, window functions, complex joins) over SQLite
- `fintech_agents/databricks_jobs.py` — Databricks-shaped jobs, retries, data-quality checks, run history
- `fintech_agents/finance_api.py` — REST + OAuth client (pagination, 429 backoff, idempotency) over a fake ERP
- `fintech_agents/eval_framework.py` — golden datasets, rubric judge, grounding checks, regression gate
- `fintech_agents/close_agent.py` — CloseAgent: traced multi-step close cycle with journal approvals
- `run_fintech.py` — end-to-end demo
- `run_close_demo.py` — Finance AI close-cycle demo
- `run_memberships_demo.py` — Commerce Memberships demo (subs, gifts, Turbo, payout reconciliation)
- `run_finance_ops_demo.py` — Finance Operations demo (invoice-to-PO matching, payroll anomaly checks)
- `tests/` — pytest suites for the ledger, MCP server, agent, close, SQL, Databricks jobs, API, eval, observability, memberships, invoice-to-PO matching, and payroll anomalies

## Run

```bash
pip install -r requirements.txt
python -m pytest -q
python run_fintech.py
python run_close_demo.py
python run_memberships_demo.py
python run_finance_ops_demo.py
```

Demo output: 3/4 ledger entries matched (1 break), variance flagged at
+12.5%, a $50 payout executed, a $25,000 payout held for approval then
approved and executed, audit chain valid, eval 2/2 golden cases passed.
Close demo: 5 invoices fetched, consolidation $84,300.00, ARR ending
$115,000.00 at 100.0% NRR, forecast variance +2.0% (not flagged),
checklist 100% done, eval 1/1 golden cases passed, close ready, AI
cost $0.005. Memberships demo: 1 Tier 2 sub, 5 anonymous Tier 1 gifts,
1 Turbo sub, Tier 1 -> Tier 3 upgrade prorated at $10.00, November
gross $58.92 over 9 charges, creator payout $29.46 at 50%, payout
reconciles 1/1, and a missing bank payout flags 1 unmatched break.
Finance Ops demo: 5 invoices, 1 matched, 4 breaks (1 price variance,
2 missing receipt, 1 missing PO), $6,200 auto-payable; payroll 6
checked, 4 anomalies (2 held: terminated employee paid, missing bank
account), 2 clean.
All data is synthetic and local; nothing here claims
production use, a real ERP/Databricks connection, or a real model call.

## Finance Innovation & Transformation layer (added Dec 11, 2026 for the eBay AI Engineer - AI & Automation role, R0075757)

`fintech_agents/finance_automation.py` — the Finance transformation shape:
rank Finance automation opportunities by value/effort/risk/data-readiness,
run controlled automation workflows (extract -> validate -> agent decision
-> human gate for high-impact actions -> publish; invalid records are
quarantined, never processed), produce decision-support variance
explanations grounded only in computed numbers, and monitor deployed
workflows for success/gate-rate drift from baseline. Deterministic,
offline, synthetic data only; a live LLM plugs into the same interfaces.
Tests: `tests/test_finance_automation.py`.
