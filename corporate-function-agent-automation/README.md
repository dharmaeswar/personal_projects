# Corporate Function Agent Automation

Role project for **FIS — Engineer II (Software Engineer II, AI agents /
automation), JR0310116, Jacksonville, FL (hybrid)**. The posting asks for
a Software Engineer II who builds full-stack software that puts AI agents
and automation to work at scale: reusable components for AI agents and
workflows, embedding with corporate function teams (finance, HR) to
rethink how they work, and using AI coding agents (Copilot / Claude Code)
with MCP servers, skills and subagents as part of everyday development.

This project is that shape, in Python: a reusable MCP-style tool server,
agent workflows for a finance team and an HR team, AI coding-agent skills
with subagent review, agent observability, and a FastAPI service with the
admin-screen endpoints — REST APIs, human approval gates, and audit logs.

All data is synthetic and seeded. No network calls, no live LLM calls, no
credentials. The agents are deterministic rule-based policies, so every
run is reproducible offline; a live LLM plugs into the same tool and
workflow interfaces. Python standard library plus FastAPI, httpx and
pytest.

## What it does

- **Reusable MCP-style tool server** (`corp_agents/mcp_server.py`) — eight
  tools for finance and HR work (`finance.get_expense`,
  `finance.check_policy`, `finance.budget_variance`,
  `finance.get_invoice`, `hr.get_employee`, `hr.onboarding_status`,
  `hr.pto_balance`, `admin.list_pending_approvals`). Each tool declares a
  JSON input schema; calls are validated before dispatch and traced with
  latency and token cost. This is the library other engineering teams
  build AI agents on top of.
- **Agent workflows** (`corp_agents/workflows.py`) — the work as a
  corporate function team does it today, mapped step by step, then
  automated through the tool server:
  - *Expense approval* (finance): fetch the report, run the policy check
    (receipt required, category auto-approve limits). Compliant reports
    auto-approve; violations route to a human approver with the violation
    listed; over-limit reports route to the manager. Nothing is approved
    by the agent that policy says a human must decide.
  - *Onboarding* (HR): drive a new hire's checklist — payroll, laptop,
    systems access, compliance training, team welcome. IT-owned steps are
    medium risk and wait on human confirmation instead of being marked
    done by the agent.
  - *Batch expense review*: one review subagent per report, findings
    merged; any blocking finding fails the review.
- **AI coding-agent skills and subagents** (`corp_agents/skills.py`) —
  three skill packs (`finance-expense-review`, `finance-budget-watch`,
  `hr-onboarding`), each with instructions and an allow-list of tools, and
  a subagent runner that fans out one reviewer per item and merges
  findings — the skills/subagents pattern AI coding agents use.
- **Agent observability** (`corp_agents/observability.py`) — every tool
  call and workflow step is traced with latency, outcome and token cost;
  a summary reports total spans, failures, average/max latency and
  estimated cost, so agent quality, reliability, latency and cost are
  measured per run.
- **FastAPI service** (`corp_agents/service.py`) — the full-stack surface:
  `GET /health`, `GET /tools`, `POST /tools/{name}`,
  `GET /workflows`, `POST /workflows/expense-approval/run`,
  `POST /workflows/expense-review-batch/run`,
  `POST /workflows/onboarding/run`, and the admin-screen endpoints
  `GET /admin/approvals`, `POST /admin/approvals/{id}/decision`,
  `GET /admin/traces`, `GET /admin/audit`. Run it with
  `uvicorn corp_agents.service:app`.

## Demo

```bash
python run_demo.py
```

Runs one expense approval (auto-approved), one routed to a human
(missing receipt + over the meals limit), a 4-report batch review, and
one onboarding run, then prints pending approvals, the trace summary
and the audit log.

## Tests

```bash
python -m pytest tests/ -q
```

**49/49 pass** (Nov 30, 2026): MCP tool validation (unknown tool, missing
/ mistyped / unexpected arguments, policy violations, budget math),
workflows (auto-approve, human routing, batch subagent review,
onboarding with IT confirmation), skills (allow-lists, subagent merge),
observability (span recording, summary math, error spans), and the
FastAPI service via TestClient (endpoints, approval decision flow,
400/404 cases, traces and audit).

## Files

- `corp_agents/store.py` — seeded synthetic data (employees, expenses,
  invoices, onboarding checklists, budgets) and workflow state.
- `corp_agents/mcp_server.py` — schema-validated, traced tool server.
- `corp_agents/skills.py` — skill packs and the subagent review runner.
- `corp_agents/workflows.py` — expense-approval, batch review, onboarding.
- `corp_agents/observability.py` — trace store and span timing.
- `corp_agents/service.py` — FastAPI app (REST API + admin endpoints).
- `run_demo.py` — end-to-end demo run.
- `tests/` — 49 pytest tests across all five modules.
