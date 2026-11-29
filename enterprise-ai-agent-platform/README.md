# Enterprise AI Agent Platform

Role project for **BlackRock — Applied AI Engineer, Software Engineering,
Associate (Req R267006)**: a next-generation enterprise AI agent platform
that lets teams create, test, deploy and operate intelligent agents at
scale — the platform the posting's team is building. It covers the
posting's core surface: full-stack agent lifecycle, agent execution, tool
integration, context and memory, multi-agent orchestration, secure
scalable APIs, durable workflow orchestration, and reusable connectors to
enterprise data, documents, databases and applications.

All data is synthetic and seeded. No network calls, no live LLM calls, no
credentials. The agents are deterministic rule-based policies, so every
run is reproducible offline; a live LLM plugs into the same orchestrator
step interfaces. Standard library only, plus pytest for tests.

## The problem

An enterprise agent platform has to do four things at once: let teams ship
agents safely (versioned, tested, deployable, retirable); ground every
answer in enterprise evidence (documents, holdings, policy) instead of
letting the model invent numbers; survive failures (a workflow that dies
halfway must resume, not restart); and prove who called what (every tool
call is scope-checked and audited). This project implements each of those
as a separate module with tests.

## What it is

- `agent_platform/registry.py` — agent lifecycle: create → test → deploy
  → retire. A new version sends a deployed agent back to testing; a
  retired agent takes no new versions.
- `agent_platform/tools.py` — tool registry with scope-based authorization
  (deny by default) and an audit log. Deterministic tools over seeded
  data: `search_documents`, `query_holdings`, `portfolio_value`,
  `check_limit` (5% single-holding limit).
- `agent_platform/retrieval.py` — RAG retrieval: deterministic
  TF-IDF-weighted token-overlap ranking over enterprise policy
  documents. Every hit carries its document id for citations.
- `agent_platform/memory.py` — short-term working memory (capped) plus
  long-term episodic memory; recall is tenant-isolated — another tenant's
  turns are never returned.
- `agent_platform/orchestrator.py` — multi-agent pipeline: planner →
  retriever → executor → composer → validator. The composer answers only
  from retrieved evidence and tool outputs, one citation per claim; the
  validator re-checks every number in the answer against tool outputs and
  rejects the answer if a number cannot be traced.
- `agent_platform/workflows.py` — durable workflow engine: steps run in
  order with per-step retries, every completed step is checkpointed to
  the run store, a failure runs compensating tools for completed steps,
  and `resume()` re-runs only the steps that have not yet succeeded.
- `agent_platform/store.py` — SQLite persistence for runs and step
  checkpoints (same table shapes as the PostgreSQL DDL in `schema.sql`).
- `agent_platform/connectors.py` — enterprise connectors: documents,
  holdings database (SQLite here; `schema.sql` is the PostgreSQL DDL),
  and a client application.
- `agent_platform/service.py` — HTTP API (stdlib `http.server`):
  `POST /agents`, `GET /agents`, `POST /agents/{id}/deploy`,
  `POST /agents/{id}/ask`, `GET /runs/{id}`, `GET /health`.

## Run it

```bash
python -m pytest -q          # 21 tests
python run_demo.py            # deploy an agent, answer a question, run a workflow
python -m agent_platform.service   # API on http://127.0.0.1:8080 (demo token: demo-token)
```

## Demo output (seeded data)

- Agent `portfolio-assistant` deployed; question "Is ACME within the
  single-holding limit?" answered from DOC-001 (5% limit) plus tool
  outputs: ACME is 12,000 shares @ $84.50 = $1,014,000.00, weight 32.71%
  — BREACH. Every number in the answer traces to a tool output.
- Portfolio value $3,099,500.00 across 3 seeded holdings.
- Workflow `daily-limit-check`: the limit-check step fails once
  (transient error), succeeds on retry (2 attempts), and all 3 steps are
  checkpointed in the run store.

## Honest limits

- The agents are deterministic policies, not a live LLM: no prompting,
  tool-use or agent reasoning is demonstrated against a real model.
- Retrieval uses TF-IDF-weighted token overlap, not a real embedding model, so
  ranking is keyword-driven, not semantic.
- The API's demo token is fixed (`demo-token`); never use it in production.
- The service is single-process with an in-memory store by default; the
  PostgreSQL schema is provided but no live database is connected.
- TypeScript / Node.js / React (the posting's core stack) are not used:
  this project is Python, matching Dharma's verified Python record. The
  full-stack surface is represented by the HTTP API, not a React UI.
