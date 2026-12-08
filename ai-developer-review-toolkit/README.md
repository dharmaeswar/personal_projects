# AI Developer Review Toolkit

A TypeScript / Node.js developer-experience toolkit for teams building
customer-facing AI developer products — the kind of tooling the ServiceNow
AI Developer products team ships. It reviews a code change in two layers:

1. **Deterministic checks** — pure functions over the diff. No model call,
   no network, no guessing. Every finding cites `file:line` and the rule
   that produced it.
2. **A grounded LLM review prompt** — a structured prompt built from the
   exact diff and the verified findings, with instructions that forbid the
   model from inventing issues it cannot point to in the change.

On top of that sits the part that makes it a platform rather than a script:
an **extension point**. Customers register their own review rules and their
own prompt templates without forking the core, so the toolkit can be
extended and customized to fit their own codebase and standards.

**All data is synthetic and local.** No real repository, review system, or
model is involved, and nothing here makes a live LLM call — the prompt is
built, not sent.

## What it does

- **Diff parsing** (`src/diff.ts`) — parses unified diffs into per-file
  changes with added-line numbers and test-file detection.
- **Deterministic rules** (`src/rules.ts`) — six built-in checks: hardcoded
  secrets, `eval`/`exec`, string-built SQL, debug output, TODO markers,
  and over-long lines. Each finding carries severity, file, line, and the
  rule id.
- **Extension registry** (`src/extensions.ts`) — `registerRule` adds or
  replaces a customer rule by id; `registerPromptTemplate` adds a named
  prompt template. The core never imports customer code.
- **Prompt builder** (`src/prompt.ts`) — builds a review prompt from the
  change summary, the verified findings, and the anti-invention
  instructions. A custom template can replace the default one.
- **Verdicts** (`src/review.ts`) — BLOCK on any blocking finding,
  NEEDS_REVIEW on large changes or missing tests, APPROVE otherwise. The
  0–100 risk score is transparent: every point comes from a named signal.
  Reviewers are suggested from a longest-prefix ownership map.
- **Reports** (`src/report.ts`) — Markdown for a human reviewer and JSON
  for a bot.
- **First-call quickstarts** (`src/quickstart.ts`) — builds a "first API
  call" guide from an endpoint's own contract (curl + JavaScript fetch),
  so the example in the docs can never drift from the code that ships.
  A DevEx team is measured by time-to-first-successful-call.
- **Developer feedback loop** (`src/feedback.ts`) — records where developers
  get stuck, rolls feedback up per area (average rating, recurring tags),
  and ranks an improvement backlog by low ratings and tags that recur.
  A tag only becomes guidance when it recurs.
- **CLI** (`src/cli.ts`) — `node src/cli.ts analyze <diff-file>
  [--format md|json] [--owners owners.json] [--prompt]`; exit code 2
  when the verdict is BLOCK.
- **AI-generated code verification** (`src/verification.ts`) — the seven
  checks a team runs on code a coding assistant wrote: provenance
  (Copilot / Azure AI / human, undeclared is a fail), licensing (declared
  third-party licenses against an allowlist), correctness, maintainability,
  security, test adequacy, and architectural fit. A security or
  correctness fail BLOCKs; any other fail or warning is NEEDS_REVIEW.
  On the sample diff the verdict is BLOCK — the planted secret fails
  both the correctness and the security checks.
- **Agent workflow** (`src/agent_workflow.ts`) — the agent-application
  surface: tools registered with the scopes they need, steps run in
  order, bounded session memory (oldest entries drop first), and a
  human-approval gate — a consequential step (write, deploy, send) is
  skipped, never executed, until a human approves that step id. Unknown
  tools and missing scopes block the step with a named reason.

## Run it

```bash
node --test tests/*.test.ts   # 41 tests, zero dependencies
node run_demo.ts              # sample change with a secret in it, plus a quickstart and a feedback backlog
node src/cli.ts analyze examples/sample.diff --owners examples/owners.json --prompt
```

Requires Node.js 22.6+ (uses built-in TypeScript type stripping — no build
step, no dependencies to install).

## Why this shape

The JD asks for clean, scalable, reusable code with code reviews and unit
testing, plus experience integrating AI into work processes. This project
answers both halves directly: the deterministic layer is the reusable,
tested engineering (41 tests, every rule and verdict pinned), and the
prompt layer is the AI integration — structured, grounded, and honest
about what the model may and may not claim. The verification layer adds
the third JD skill verbatim — provenance, licensing, correctness,
maintainability, security, test adequacy and architectural fit of
generated code — and the agent workflow adds the agent-application half:
tool integrations, workflow, memory, and a human-approval gate. The
quickstart generator and the feedback backlog are the DevEx half: they
measure and shorten the path from a developer's first API call to
production.
