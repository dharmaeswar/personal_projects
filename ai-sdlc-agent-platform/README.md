# AI SDLC Agent Platform

An agentic platform for the software development lifecycle — the kind of
thing a CrowdStrike AI SDLC Engineer builds: agents that carry well-scoped
work from code generation through review, testing and release, grounded in
a graph of the codebase, routed to the cheapest model that can do each job,
and graded by benchmarks on real-world tasks instead of by intuition.

## What it does

- **Agentic SDLC workflow** (`sdlc_agents/agents.py`) — four stage agents run
  in order over a ticket: CodeGen grounds the ticket in the context graph,
  reads the target file and emits a patch that must parse; Review fans out
  to one subagent per changed file and merges findings (blocking findings
  fail the stage); TestGen generates parameterized cases from the fix type
  and runs them against the patched function in an isolated namespace;
  Release is a gate — any failed gate blocks the release and names the
  reason. Every stage acts through the tool server, so every action is
  traced.
- **Graph-based context grounding** (`sdlc_agents/context_graph.py`) —
  a knowledge graph over files, functions, tests and tickets (defines /
  tested_by / fixes edges). `ground()` ranks nodes by token overlap plus a
  one-hop boost, so a matched function pulls in its file, tests and tickets.
  First-try hit rate on the seeded tickets is 1.0 — no multi-turn search.
- **MCP-style tool server** (`sdlc_agents/tools.py`) — tools declare JSON
  input schemas; calls are validated before dispatch and traced with
  latency and cost.
- **Model routing** (`sdlc_agents/routing.py`) — each task type has a
  capability floor (codegen 0.80, review 0.65, testgen 0.70, triage 0.50);
  the router picks the cheapest model that meets it, honours latency
  budgets, and records every decision in a spend ledger.
- **Benchmark suites** (`sdlc_agents/benchmarks.py`) — tasks graded on
  bug detection, review quality and latency against known expected answers;
  A/B comparison with per-kind deltas and a verdict; Pareto-frontier
  tracking over (cost, quality) points.
- **Developer feedback loop** (`sdlc_agents/feedback.py`) — after each stage an engineer records whether the agent's output was accepted, edited or rejected, with a 1–5 rating and short tags. The log rolls up into an acceptance rate per stage and a lessons-learned list: a tag becomes team guidance only when it recurs. `run_demo.py` seeds 6 demo feedback records; the roll-up lands in `sdlc_report.json` and `DASHBOARD.md`.
- **Reusable CI/CD pipeline templates** (`sdlc_agents/pipeline_templates.py`, added
  Dec 9, 2026 for the Comcast FreeWheel Software Engineer 2, Platform
  Engineer, AI-SDLC role, R450315) — golden-path templates (`python-service`,
  `ai-sdlc`, `python-library`) that render GitHub Actions workflows: stages
  become jobs chained with `needs`, so a failed gate stage blocks everything
  after it; gate stages (`tests`, `lint`, `security-scan`, `ai-review`) are
  named in the workflow, and approval stages get an `environment:` block.
  `validate()` rejects duplicate stage names, empty stages, and unknown
  gates before anything renders. The `ai-sdlc` template runs the four stage
  agents as pipeline jobs — codegen, AI review gate, testgen, release gate.
- **Observability** (`sdlc_agents/observability.py`) — every run lands in
  SQLite; the dashboard reports pass rate by stage, spend by model, blocked
  releases, and unreviewed auto-merges (0 by design — the release gate
  blocks auto-merge past a failed gate).

## Run it

```bash
pip install -r requirements.txt   # pytest only
python -m pytest -q               # 62 tests
python run_demo.py                # seeded run; writes sdlc_report.json + DASHBOARD.md
```

## Demo results

- 3 seeded tickets (off-by-one, bare except, missing validation): all four
  stages pass on every ticket; grounding first-try hit rate 1.0.
- 9 tool calls, 0 failed; model spend $11.30 across the run (ledger total).
- Benchmark suite (6 tasks): improved agent scores 1.0 mean, 1.0 pass rate;
  A/B vs a generic baseline: delta +0.667, verdict "candidate wins".
- Pareto frontier over (cost, quality): (0.02, 0.55), (0.10, 0.82), (0.35, 0.93).
- Dashboard: 12 stage runs, 100% pass rate, 0 blocked releases.
- Developer feedback (6 seeded demo records): 67% acceptance rate, average rating 3.83 / 5; lessons learned — `clean-patch` (2x, codegen), `needs-test` (2x, codegen + testgen).

## Why this fits Comcast FreeWheel — Software Engineer 2, Platform Engineer, AI-SDLC (R450315)

Updated Dec 9, 2026 for Comcast's FreeWheel Developer Experience role, which builds self-service platforms, CI/CD capabilities, automation, and developer tools, plus tooling and workflows for an AI-enabled SDLC. The JD's work maps onto this platform feature by feature:

- **Self-service platforms and developer tools** — the tool server, context graph, and model router are the shared platform services the stage agents build on; the feedback loop and dashboard are the developer-facing surfaces engineers use to judge agent output.
- **CI/CD platforms, pipelines, and reusable workflows** — the new pipeline-templates module ships golden-path templates that render GitHub Actions workflows with gated, chained jobs, so every service gets the same lint/test/scan/build/deploy discipline.
- **AI-SDLC tooling and workflows** — the four stage agents carry a ticket through code generation, review, testing, and a release gate, and the `ai-sdlc` pipeline template runs them as CI jobs.
- **Evaluating emerging technologies with proof-of-concepts** — the benchmark suites grade agent work against known answers with A/B verdicts and Pareto-frontier tracking, so a new tool is adopted on measured evidence.
- **Automated testing, monitoring, observability, and security controls** — 62 pytest tests; every run lands in SQLite with pass rates, spend, and blocked releases on the dashboard; the review agent blocks secrets and `eval()` in diffs.

## Why this fits Rocket Servicing Tech — Software Engineer I (R-083877)

Updated Nov 30, 2026 for Rocket's Servicing Tech role, which builds AI-enabled developer tooling and agentic systems for the servicing platform teams. The JD's work maps onto this platform feature by feature:

- **AI-assisted engineering workflows** — the four stage agents (CodeGen, Review, TestGen, Release) carry a ticket through code generation, review, testing and release under a release gate.
- **AI integrations (Copilot / Claude Code / Cursor)** — the feedback loop records which coding assistant produced each stage's output and whether the engineer accepted, edited or rejected it, so tooling choices are graded on evidence, not preference.
- **Context engineering (prompt management, knowledge packaging, evaluation)** — the context graph packages file/function/test/ticket knowledge for grounding; the benchmark suites are the evaluation framework, grading agent work against known answers with A/B verdicts.
- **AI in CI/CD, testing and developer feedback loops** — the release gate blocks a failed stage, the observability store records every run, and the feedback loop turns recurring engineer verdicts into documented lessons learned for team adoption.

One real bug found and fixed by the tests: the codegen snippet for the
bare-except fix was an `except` clause with no `try`, so the generated patch
did not parse — the snippet is now a complete try/except block.

## Honest limits

All repo files, tickets and benchmark tasks are synthetic and seeded; no
real CrowdStrike code, model, or developer data is involved. The stage
agents are deterministic rule-based stand-ins, not live LLM calls — the
harness, tool schemas, grounding, routing and gates are the real platform,
and swapping in a coding-agent SDK means replacing the decision logic
inside each stage. The model capability/cost/latency table is illustrative,
not measured on any real model. The "API" is in-process, the store is
SQLite, and the demo runs 3 tickets, not production scale. Not implemented:
a live LLM call, real Kubernetes deployment, real event-pipeline
instrumentation at CrowdStrike scale, or a production benchmark program.
