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

## Run it

```bash
node --test tests/*.test.ts   # 28 tests, zero dependencies
node run_demo.ts              # sample change with a secret in it, plus a quickstart and a feedback backlog
node src/cli.ts analyze examples/sample.diff --owners examples/owners.json --prompt
```

Requires Node.js 22.6+ (uses built-in TypeScript type stripping — no build
step, no dependencies to install).

## Why this shape

The JD asks for clean, scalable, reusable code with code reviews and unit
testing, plus experience integrating AI into work processes. This project
answers both halves directly: the deterministic layer is the reusable,
tested engineering (28 tests, every rule and verdict pinned), and the
prompt layer is the AI integration — structured, grounded, and honest
about what the model may and may not claim. The quickstart generator and
the feedback backlog are the DevEx half: they measure and shorten the
path from a developer's first API call to production.
