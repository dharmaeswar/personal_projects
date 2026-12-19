# MCP Core Tool Platform

**Update Dec 19, 2026 for Thomson Reuters — Software Engineer I, CoCounsel
Application Experience (req100198 / JREQ206320):** new module
`mcp_core/app_experience.py` models the guardrails an agentic product
experience needs — agent task delegation with a tool allow-list, step
budget and human approval gates for write tools, claim/citation
validation with safe fallback instead of unsupported answers, plus
frontend experience checks a React/TypeScript surface can run in CI
(accessibility labels, WCAG contrast ratio, bundle/p95 performance
budget). 11 new tests (`tests/test_app_experience.py`); full suite
133 passed. Deterministic and offline: no live LLM, MCP server, or
Thomson Reuters system is called or claimed; all data is synthetic.
Run: `python -m mcp_core.app_experience`.

A working implementation of the **Model Context Protocol (MCP) core** — the
protocol layer that lets AI agents discover and call tools, read resources,
and use prompts through one typed, versioned, access-controlled interface.

Built as a portfolio project for the **GitHub — Software Engineer II, MCP
Core** role (Req 7070): the team builds and operates the MCP Platform that
enables AI agents to securely and efficiently access the right tools, data,
and context at GitHub. This project implements the protocol itself, not a
single integration: JSON-RPC 2.0 framing, the initialize handshake with
capability negotiation, a versioned tool registry with JSON Schema
validation, scope-based authorization with deny-by-default, resource and
prompt primitives, session management, audit logging, and health metrics —
plus a stdio transport so a real MCP client can talk to it.

All tools, resources, and data here are synthetic and seeded in memory. No
network calls, no model calls, no credentials, no real GitHub data. Python
standard library only at runtime; pytest for tests.

## What it does

- **JSON-RPC 2.0 framing** (`mcp_core/jsonrpc.py`) — requests, responses,
  notifications, and batch messages, with the standard error codes
  (-32700 parse, -32600 invalid request, -32601 method not found,
  -32602 invalid params, -32603 internal). Malformed frames are rejected
  with the right code, never answered with a crash.
- **Lifecycle handshake** (`mcp_core/protocol.py`) — `initialize` negotiates
  the protocol version from the versions both sides support and exchanges
  client/server capabilities; the server refuses every other method until
  the client sends `notifications/initialized`. `ping` proves liveness;
  `shutdown`/`notifications/exit` close a session cleanly.
- **Tool registry** (`mcp_core/tools.py`) — tools carry a name, description,
  JSON Schema input contract, required scopes, and a version. `tools/list`
  returns the contract; `tools/call` validates arguments against the schema
  before any handler runs, so a bad call fails fast with a typed error.
  A newer tool version keeps the old one working (deprecation, not breakage).
- **Schema validation** (`mcp_core/schema.py`) — a small JSON Schema
  validator: types, required fields, nested properties, enums, numeric
  bounds, string length, arrays, and `additionalProperties: false`. Unknown
  fields and wrong types are reported by field name.
- **Resources and prompts** (`mcp_core/resources.py`, `mcp_core/prompts.py`)
  — `resources/list` / `resources/read` serve versioned content behind URI
  templates (`repo://{owner}/{repo}/README`), and `prompts/list` /
  `prompts/get` render prompt templates with validated arguments, so agents
  get context through the same typed surface as tools.
- **Authorization** (`mcp_core/authz.py`) — every tool call is checked
  against the caller's scopes before it runs. Deny-by-default: a call with
  no matching allow rule is denied, and every decision — allow or deny —
  is written to the audit log with caller, tool, scopes, and reason.
- **Server** (`mcp_core/server.py`) — `MCPServer` dispatches every method,
  owns session state, records per-method latency and error counts, and
  exposes a health snapshot (methods served, error rate, slowest method)
  for on-call triage. One server instance serves many sessions; sessions
  never share state.
- **Transports** (`mcp_core/transport.py`) — a stdio transport
  (newline-delimited JSON, the standard MCP local transport) and an
  in-memory transport used by the tests, so the same server code runs
  under both.
- **Demo tools** (`mcp_core/demo_tools.py`) — three synthetic tools over
  seeded in-memory data: `repo_search` (search a small repo index),
  `issue_create` (open an issue in a seeded repo), and `file_read` (read a
  seeded file). They exist to exercise the protocol end to end; nothing
  here touches a real repository.

## Partner Integrations (new in 0.2.0)

The Partner Integrations surface sits on top of the MCP core: partner apps
(Google Workspace, Microsoft 365, Slack, Claude, ChatGPT) reach content
through the same versioned, scope-checked tools, with three controls that
keep agent connections safe (`mcp_core/partner.py`):

- **Evals** — seeded scenarios score whether an agent picks the right tool
  with the right arguments. A good agent passes 3/3; a sloppy one fails on
  wrong arguments; a hallucinating one is caught inventing tools that do
  not exist. Run it as the `partner_eval_run` tool (`agent`: `good`,
  `sloppy`, or `hallucinating`).
- **Guardrails** — enterprise policy checked before a tool runs, as the
  `partner_guardrail_check` tool: unknown tools, partners reaching outside
  their allowed tool list, missing scopes, path traversal (`..` or absolute
  paths), and write tools without recorded human approval are all denied
  with a named rule, and every decision is audited.
- **Cross App Access** — a user links a partner app once and the partner
  gets a scoped, expiring token derived from the user's own scopes, so it
  connects without a separate sign-in and never holds more privilege than
  the user. Tokens are bound to one partner, expire, and can be revoked;
  issue them with the `partner_cross_app_issue` tool.

```bash
python run_demo.py   # also runs a good-agent eval, a hallucinating-agent eval,
                     # a denied path-traversal guardrail check, and a Cross App
                     # Access token issue
```

## Cortex Tools update (Dec 7, 2026)

Updated for the **Snowflake — Software Engineer, Cortex Tools** role
(REQ21759): the team builds the systems that let Cortex agents take action
— discovering tools, accessing data, calling APIs, and completing workflows
securely and reliably across environments, geographies, and compliance
jurisdictions. The new layer is `mcp_core/cortex.py`:

- **Scoped discovery** — a tool is visible only in the environments and
  jurisdictions it is enabled for, so an EU agent never sees a US-only
  tool and a dev agent never sees a prod-only one. Deprecated versions
  stay listed so existing callers can migrate instead of breaking.
- **Fault-tolerant execution** — transient, rate-limited, and timeout
  failures retry with exponential backoff (1s, 2s, 4s — recorded, never
  slept); validation and authorization failures fail fast. An idempotency
  key makes a retried call return the first result instead of running the
  tool twice.
- **Typed errors** — every failure carries a code (`TRANSIENT`,
  `VALIDATION`, `AUTHZ`, `NOT_FOUND`, `TIMEOUT`, `RATE_LIMITED`,
  `INTERNAL`) and a `retryable` flag, so callers and on-call can tell a
  bad call from a sick dependency at a glance.
- **Observability** — per-tool call counts, errors by code, latency, and
  error rates in a health snapshot for on-call triage.

## Senior Cortex Tools update (Dec 9, 2026)

Updated for the **Snowflake — Senior Software Engineer, Cortex Tools**
role (Ashby 84a3407e): the Senior role adds owning major platform
capabilities, leading technical design, architecting fault-tolerant
systems, driving workstreams end to end through rollout and operational
excellence, establishing reusable patterns and standards, and mentoring
other engineers. The new layer is `mcp_core/readiness.py`:

- **Readiness gates** — named checks (tests passing, versioned contract,
  error budget, authorization coverage, docs present) evaluated to a
  pass/fail report. A failed required gate blocks promotion; a missing
  gate counts as failed, so a check that was never run can never
  silently pass. Advisory failures are listed, not hidden.
- **Error budget** — the registry's own per-tool error rates are checked
  against a 1% budget, and the observed rate is the source of truth: a
  tool failing in canary cannot be promoted on a hunch.
- **Staged rollout** — dev → staging → canary → prod, each stage naming
  the gates it requires. Promotion only happens when the report is
  ready; every attempt is recorded in history. Rollback is always
  allowed, so a bad rollout is reversible without passing gates.

## Deterministic agent-harness controls (Dec 11, 2026)

Updated for a **Senior Software Engineer** role building AI agents for
cyber defense over MCP (full-stack platform, agent harness, evaluation
frameworks, platform/access controls). Where predictable enforcement
matters, controls are deterministic code, not model judgment. The new
layer is `mcp_core/controls.py`:

- **Rate limiting** — per-caller, per-tool sliding-window limit; excess
  calls are rejected with a typed error and a retry-after hint.
- **Call deduplication and caching** — an identical call (same caller,
  tool, canonical arguments) inside its TTL replays the cached result
  instead of re-executing, so agent retries stay fast and cost-aware.
  Failed calls are never cached, so a retry really re-runs.
- **Input guard** — prompt-injection phrasing, secret-shaped strings, and
  oversized payloads in tool arguments are blocked before any handler
  runs.
- **Guarded executor + audit trail** — guard → rate limit → dedupe →
  execute, in that fixed order, with every decision (executed, replayed,
  blocked, throttled, failed) appended to an audit log for sensitive
  operations. The clock is injectable, so behavior is deterministic
  under test.

## Run it

```bash
pip install -r requirements.txt
python -m pytest tests/ -q
python run_demo.py
echo '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"demo","version":"1.0"}}}' | python run_server.py
```

## Layout

```
mcp_core/
  jsonrpc.py    JSON-RPC 2.0 messages and error codes
  protocol.py   initialize handshake, capability negotiation, lifecycle
  schema.py     JSON Schema validation (subset)
  tools.py      versioned tool registry
  resources.py  resource registry with URI templates
  prompts.py    prompt registry with argument validation
  authz.py      scope-based authorization, audit decisions
  server.py     MCPServer dispatch, sessions, metrics, health
  transport.py  stdio + in-memory transports
  demo_tools.py synthetic demo tools over seeded data
  partner.py    Partner Integrations: evals, guardrails, Cross App Access
  cortex.py     Cortex Tools: scoped discovery, fault-tolerant execution,
                typed errors, idempotency, per-tool observability
  readiness.py  Senior Cortex Tools: readiness gates, error budget,
                staged rollout (dev → staging → canary → prod), rollback
  controls.py   deterministic controls: rate limits, call dedupe/cache,
                input guard, guarded executor with audit trail
  cli.py        demo CLI
tests/          122 tests across the protocol, registry, authz, server, partner,
                Cortex Tools, readiness, and deterministic-controls surfaces
```
