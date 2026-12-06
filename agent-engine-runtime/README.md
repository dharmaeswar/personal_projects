# Agent Engine Runtime

The core of an agent development platform, built for the **MongoDB —
Software Engineer 3, Atlas Agent Engine** role (REQ 4273615111): an agent
runtime with concurrent execution, session memory, a retrieval layer,
and an identity & governance layer — the runtime, memory, retrieval,
identity, and governance layers the JD names.

**Update for the Perplexity — Member of Technical Staff (AI Software
Engineer, Agent Engine)** role (Dec 6, 2026): three new modules for the
areas this JD names — execution environments (`agent_engine/
executors.py`: local, headless, and custom executors behind one
interface, with interactive steps skipped in headless runs), payload
classification (`agent_engine/payloads.py`: deterministic block /
needs-approval / allow verdicts on tool-call payloads, enforced by a
`PayloadGate` in front of the tool registry), and a simulated browser
harness (`agent_engine/browser.py`: CDP-style commands, Playwright-style
locators, and extension hooks over seeded pages — a deterministic
simulator, not a real browser).

All data is synthetic and seeded. No network calls, no model calls, no
credentials. Standard library only, plus pytest for tests.

## What it does

- **Agent runtime** (`agent_engine/runtime.py`): steps run in order with
  shared context; a failing step retries with exponential backoff; a
  per-run step budget stops runaway agents; `run_many` runs several
  agents concurrently in a thread pool and returns results in task order.
- **Session memory** (`agent_engine/memory.py`): short-term working memory
  (capped, most-recent-first) plus long-term episodic memory. Recall ranks
  past turns by token overlap with a recency bonus — and never returns
  another tenant's episodes.
- **Retrieval layer** (`agent_engine/retrieval.py`): a deterministic
  token-overlap index over tools, knowledge docs, and runbooks, with a
  length penalty so a short on-topic document outranks a long loose one.
- **Identity & governance** (`agent_engine/governance.py`): tools are
  registered with required scopes (MCP/A2A style). A call is allowed only
  when the caller's tenant matches the resource tenant, the caller holds
  every required scope, and no deny policy matches. Deny-by-default: with
  no matching allow policy the call is denied. Every decision is written
  to an audit log.
- **Developer CLI + SDK** (`agent_engine/cli.py`, `agent_engine/sdk.py`):
  `Engine` wires the pieces together; the CLI lists tools/agents, runs an
  agent, recalls history, and searches the knowledge index.
- **Execution environments** (`agent_engine/executors.py`): one `Executor`
  interface; `LocalExecutor` runs in-process, `HeadlessExecutor` runs in
  a worker thread and skips interactive steps (a headless run has nobody
  to answer a prompt), `ExecutorRegistry` registers custom executors by
  name. Every run records which environment ran it.
- **Payload classifier** (`agent_engine/payloads.py`): deterministic
  verdicts on tool-call payloads — destructive actions and unallowlisted
  external destinations are blocked, payloads carrying email/SSN/card
  patterns or oversized bodies need approval, everything else is allowed.
  `PayloadGate` enforces the verdict before the tool registry dispatches.
- **Simulated browser harness** (`agent_engine/browser.py`): seeded pages,
  CDP-style `Page.navigate` / `Runtime.evaluate` / `DOM.querySelector`
  dispatch, Playwright-style locators (`text_content`, `click`, `fill`),
  and `BrowserExtension` hooks that observe navigations and commands.
  Deterministic and offline — a harness shape, not a real browser.

## Run it

```bash
pip install -r requirements.txt
python -m pytest tests/ -q
python run_demo.py
python -m agent_engine.cli list-tools
python -m agent_engine.cli run demo --question "refund policy"
python -m agent_engine.cli search "refund policy"
```

## Test results

**46 passed, 0 failed** (goal venv Python 3.12, pytest 9.2.0).

Coverage: step order and shared context, retry-then-recover, give-up
after retries, step-budget exceeded, concurrent `run_many` (4 agents
finish faster than sequential), working-memory cap, episodic recall
ranking, cross-tenant recall isolation, retrieval ranking and kind
filter, deny-by-default, scope checks, deny-beats-allow, cross-tenant
denial, audit logging, end-to-end demo agent, and CLI commands — plus
the Perplexity update: local/headless/custom executors, interactive-step
skipping in headless runs, executor registry rules, payload allow /
needs-approval / block verdicts and gate enforcement, and the browser
harness (navigation, CDP dispatch, locators, extension observation).

## Honest limits

The demo agent, tools (calculator, echo), and knowledge docs are seeded
fixtures, not a production agent platform. The retrieval ranking is
token overlap, not embeddings or vector search. The runtime is threaded,
not distributed — it demonstrates the execution, budget, and retry
semantics, not a scaled-out service. Concurrency is verified at demo
scale (4 agents); timings are not production benchmarks. The browser
harness is a deterministic simulator over seeded pages: it demonstrates
CDP command dispatch, locator handling, and extension observation, not
real browser automation — no browser binary, no network, no real pages.
The payload classifier is rule-based (patterns and allowlists), not a
model, and its PII rules catch shaped patterns, not all personal data.
