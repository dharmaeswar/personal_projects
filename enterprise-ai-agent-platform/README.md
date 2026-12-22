# Enterprise AI Agent Platform

Updated Dec 22, 2026 for **Verizon — Engineer II, AI/ML Engineering
(R-1105151, Irving TX)**: new module `agent_platform/genai_evals.py`
adds programmatic GenAI evaluation and governance for agentic/RAG
systems — groundedness and hallucination scoring from citation
coverage, task-success, latency (p95) and cost gates before/after
deployment, guardrail checks (PII patterns, blocked terms), model
routing under cost/latency budgets, and semantic-cache key
normalization. 14 new tests (`tests/test_genai_evals.py`, all
passing). Synthetic and offline: no live LLM, Vertex AI, Bedrock,
vector database or Verizon system is called or claimed.
Run: `python -m agent_platform.genai_evals`.

Updated Dec 17, 2026 for **Verizon — Forward Deployed AI Engineer
(R-1104959, Basking Ridge NJ)**: new module
`agent_platform/forward_deployed.py` models the forward-deployed loop —
discovery triage deciding AI vs simple automation vs process change with
monthly-hours ranking, a retrieval pipeline (search, team/access
filtering, re-ranking, TTL caching), an agent workflow with audit logging,
approval steps, human review for low-confidence/high-impact cases and a
safe fallback when no evidence is retrieved, and an evaluation monitor
tracking quality, p95 latency, cost and wrong-answer rate with alerts.
14 new tests (`tests/test_forward_deployed.py`, all passing). Synthetic
and offline: no live LLM, Domino, Airflow, Kubernetes or Verizon system
is called or claimed. Run: `python -m agent_platform.forward_deployed`.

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

Updated Dec 5, 2026 for **C.H. Robinson — Software Engineering III, AI
Platform (Req R49929)**: the team builds shared tools, frameworks and
patterns so product teams ship faster, including agentic workflows. Two
new modules target that surface directly — `model_providers.py` (one
interface for cloud-hosted models, Azure Cognitive Services and Google
Vertex AI) and `mcp.py` (an MCP JSON-RPC 2.0 adapter over the tool
registry, so agents discover and call tools through a typed, versioned,
scope-checked protocol) — plus `ToolRegistry.list_tools()` to publish tool
contracts for discovery.

Updated Dec 5, 2026 for **Target — Sr Engineer, Agentic Developer AI
Platform / ThinkTank (Req R0000482170)**: the team builds Target's
enterprise platform for developing, evaluating, deploying, and operating
intelligent AI agents at scale. Two new modules target that surface
directly — `evaluation.py` (offline test suites with per-category quality
metrics plus online sampled evaluation that flags drift against the
offline baseline) and `observability.py` (per-run tracing spans, dashboard
aggregates for success rate and p50/p95 latency, and alert rules that fire
before a degrading agent reaches more users).

Updated Dec 9, 2026 for **Target — Sr Engineer, Forward Deployed
Engineer (FDE), AI Platforms team (Req R0000475428)**: the team embeds
with product teams to productionize AI-powered applications on the
enterprise platform and turns repeatable solutions into reusable
platform capabilities. New module `fde_kit.py` targets that surface
directly — `Engagement` (the discover → prototype → evaluate →
harden → handoff lifecycle with a production-readiness verdict from
the offline evaluation), `ReferenceApp` (a retrieval-grounded
reference implementation that cites a document id per claim and
refuses when no enterprise evidence matches), `PatternLibrary`
(patterns harvested from engagements, promoted to named platform
capabilities only on an explicit decision), and `ClientSdk` (one
traced, dashboard-recorded call that retrieves context and returns a
grounded answer, so product teams adopt the platform through a single
stable surface). Demo run: 4/4 offline eval cases pass, readiness
READY, grounded rate 0.67 over 3 demo questions (one refused for no
evidence).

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
- `agent_platform/model_providers.py` — cloud-hosted model interface:
  `ModelProvider.complete()` with usage (tokens, latency) on every
  response. `AzureCognitiveServicesProvider` and `VertexAIProvider` are
  deterministic offline stubs answering only from a seeded prompt map;
  an unseeded prompt raises instead of inventing an answer. A real
  deployment swaps the stub body for an HTTP call; agents and the
  registry never change. `ProviderRegistry` resolves providers by name.
- `agent_platform/mcp.py` — MCP JSON-RPC 2.0 adapter over the tool
  registry: `initialize` negotiates the protocol version,
  `tools/list` publishes each tool's typed input schema, `tools/call`
  validates arguments and enforces caller scopes before dispatch.
  Standard error codes; notifications get no response; batches supported.
- `agent_platform/evaluation.py` — offline evaluation suites: scored test
  cases with per-category pass rates and average latency, plus online
  evaluation that samples production runs and flags drift when sampled
  quality falls below the offline baseline.
- `agent_platform/observability.py` — per-run tracing spans with a
  slowest-span lookup, dashboard aggregates (success rate, p50/p95
  latency, errors by category), and alert rules that fire when a metric
  crosses its threshold.
- `agent_platform/fde_kit.py` — forward-deployed engineering kit:
  engagement lifecycle with a readiness verdict, retrieval-grounded
  reference app, pattern library with explicit promotion, and a thin
  client SDK over the platform.

## Run it

```bash
python -m pytest -q          # 84 tests
python run_demo.py            # deploy an agent, answer a question, run a workflow
python run_fde_demo.py        # FDE engagement: reference app, eval gate, readiness, handoff
python run_payments_demo.py   # merchant-support agent, anomaly scan, chargeback Q&A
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

## Payments agent pack (added Dec 2026 for the Worldpay Senior Associate AI Engineer role, Req R0077896)

The same platform, pointed at payments work — the posting's team builds
digital agents, conversational AI, intelligent automation and pattern
recognition for a payments enterprise, with GenAI/RAG and MLOps:

- **Merchant-support agent** (`payments.py`): answers chargeback,
  settlement, refund, PCI and dispute-evidence questions only from
  retrieved policy passages and transaction records, with one citation
  per claim; a question with no matching passage says so instead of
  guessing. Seeded policy: 120-day chargeback window, 10-business-day
  evidence deadline, T+1 settlement, tokenized card data.
- **Pattern recognition** (`flag_anomalies`): deterministic rules over
  13 seeded transactions — amount over 3x the merchant median ticket,
  velocity bursts (over 5 transactions by one merchant in one hour),
  cross-border high-value (card country differs, amount over $200).
  Demo run flags 8: one $480.00 outlier against a $51.88 median, one
  $310.00 cross-border transaction, and six transactions in one hour.
- **Payments tools** (`tools.py`, scope `payments:read`):
  `search_payments_policy`, `lookup_transaction`, `flag_anomalies`,
  `settlement_status` — same scope-checked, audited registry as the
  portfolio tools. Settlement is T+1 business day: a Friday transaction
  settles Monday.
- `run_payments_demo.py` deploys the `merchant-support` agent, runs the
  anomaly scan, and answers a chargeback question grounded in PAY-001.

## Treasury Command Center (added Dec 9, 2026 for the Charles Schwab — Software Engineer, AI Platform role, 2026-133083)

A Treasury Command Center on the platform: the cloud-native data, CI/CD, and AI-agent surface the Schwab Treasury Cloud & AI Platforms posting names, built on GCP-shaped services.

- `agent_platform/treasury_kit.py` — `TreasuryDataPipeline` ingests seeded Treasury position rows, validates them (required fields, known function and currency, non-negative amounts), converts amounts to USD, and loads them into per-function warehouse tables with a data-quality report; `TreasuryCommandCenter` routes an analyst question to liquidity, risk, and capital specialist agents that answer from retrieved Treasury policy documents and deterministic tool outputs (liquidity coverage ratio, CET1 ratio, funding mix) with one citation per claim; `GcpDeployment` is the validated deployment descriptor — Cloud Run service, BigQuery dataset, Cloud Storage bucket, Cloud Build CI/CD steps, Terraform-shaped variables.
- `run_treasury_demo.py` — loads 7 seeded positions (load rate 1.0), reports LCR 137.1% and CET1 11.71%, answers 3 analyst questions, and runs the offline evaluation gate.
- `tests/test_treasury_kit.py` — 16 tests: pipeline validation and rejection, currency conversion, LCR/CET1 math, agent routing and citations, the 3/3 offline eval gate, and GCP descriptor validation.

Demo run: 7/7 rows loaded, LCR 137.1% (above the 100% minimum), CET1 11.71% (above the 10.5% minimum), funding $480.0M with secured share 62.5%; offline eval 3/3 cases pass. All data is synthetic and seeded; no real Schwab data is used.

## Natural-language assistant skills (added Dec 10, 2026 for Esri SDE I - AI Assistant, Req 2026-4848)

An AI Assistant framework with framework-based skills, prompts and agents
in Python (`agent_platform/assistant_skills.py`): three skills
(search-catalog, explain-layer, summarize-analysis), each with its own
prompt template; embedding-cosine skill routing and catalog retrieval;
and a typed state graph (route -> retrieve -> prompt -> answer ->
validate, with a refuse edge) orchestrating the agent. Answers are
extractive with one citation per claim and refuse when unsupported.
Embeddings are deterministic hashed token vectors and generation is a
local stand-in: no live LLM, LangChain, Semantic Kernel, LangGraph, GIS
or ArcGIS system is called, and the catalog is synthetic and seeded.
`tests/test_assistant_skills.py` adds 10 tests (110 total passing).

## Interaction pipeline update (Dec 11, 2026)

Updated for an early-career Software Engineer role on an enterprise AI
platform team (backend services, REST APIs, event-driven systems, ML
model API integration). New module
`agent_platform/interaction_pipeline.py`: interaction events (voice,
chat, email, ticket) are validated, de-duplicated by idempotency key,
queued, and enriched (sentiment + topics) through a deterministic
offline model-client seam that a real ML model API plugs into.
Transient model API failures retry up to 3 attempts, then the event
goes to a dead-letter list with its error and full status timeline
(queued -> processing -> enriched / dead_letter) for debugging, plus
pipeline metrics (submitted, duplicates, enriched, retries,
dead-lettered). `tests/test_interaction_pipeline.py` adds 7 tests
(117 total passing).

## Honest limits

- The agents are deterministic policies, not a live LLM: no prompting,
  tool-use or agent reasoning is demonstrated against a real model.
- Retrieval uses TF-IDF-weighted token overlap, not a real embedding model, so
  ranking is keyword-driven, not semantic.
- The payments anomaly detector is deterministic rules, not a trained
  model: no classification, NLP or computer-vision model is trained or
  served here, and no real payment data or API is used.
- The API's demo token is fixed (`demo-token`); never use it in production.
- The service is single-process with an in-memory store by default; the
  PostgreSQL schema is provided but no live database is connected.
- The model providers are offline stubs: no Azure or Vertex AI call is
  made, and an unseeded prompt raises rather than answering. No live
  cloud-hosted model use is demonstrated.
- The MCP adapter covers `initialize`, `ping`, `tools/list` and
  `tools/call` only — no resources, prompts, sampling or stdio transport.
- TypeScript / Node.js / React (the posting's core stack) are not used:
  this project is Python, matching Dharma's verified Python record. The
  full-stack surface is represented by the HTTP API, not a React UI.

## Update Dec 12, 2026 — Compass Group / Bon Appetit Enterprise AI Solutions Engineer (Req 1597097)

New module `agent_platform/food_service_ai.py` for the posting's named
systems, as deterministic offline stand-ins (synthetic data, no GCP/LLM
calls): labor forecasting (seasonal-naive + trend blend with backtest MAPE,
covers → labor hours), allergen identification via retrieval over recipe
documents with citations and refusal without evidence (never asserts a dish
is allergen-free from absence of evidence), DLP/PII scrubbing (email, phone,
SSN, card) before ingestion, prompt-threat screening (Model Armor-shaped),
and an IAM least-privilege check flagging over-broad service-account roles.
7 new tests in `tests/test_food_service_ai.py`; 124 tests pass total.
