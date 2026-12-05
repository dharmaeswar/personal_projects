# FNOL Concierge Eval Agent

A first-notice-of-loss (FNOL) claims-intake agent plus the evaluation loop
that keeps it honest — the kind of system Guidewire's Concierge builds for
P&C carriers: an omnichannel AI agent that takes a claim over the phone,
asks the questions a good adjuster would ask, retrieves policy and coverage
data, calls tools into core claims systems, and hands off to a human when it
should stop.

Built for the **Guidewire — Senior AI Engineer (JR_15324)** application.
The core problem in the JD is the model's unpredictability: the agent must
behave predictably enough to trust in a regulated event where a missed
question early means a bigger loss reserve later. So this project ships the
agent **and** the evidence layer: golden sets, trajectory evaluation, a
rubric LLM-as-judge, error analysis on call traces, latency budgets, and a
release gate that decides what ships.

**All data is synthetic and seeded. No real policies, policyholders, claims,
or model calls.** The "model" is a deterministic simulator (`model.py`)
whose miss rate is a parameter, so the eval loop can measure exactly how
much a hardening step (self-check, grounding check, handoff rule) improves
behavior. Standard library only, plus pytest for tests.

## The problem

An intake agent that misses the incident date, invents a coverage limit, or
keeps talking past the point where a human should take over is worse than no
agent at all. Three things go wrong without an eval loop:

1. The model drops a required question and the claim is filed incomplete.
2. The model states a coverage fact it never retrieved — a hallucinated limit
   that changes the reserve.
3. Nobody can tell whether a prompt change made the agent better or just
   different, because there is no scored golden set gating the release.

This project is that layer: a tool-using intake agent, a retrieval layer
over synthetic policy documents, and an eval harness with a versioned golden
set, trajectory scoring, a judge, error analysis, and a release gate.

## What it does

- **Intake agent** (`fnol_agent/agent.py`) — walks the five required FNOL
  questions (incident date, location, parties involved, damage, injuries),
  retrieves coverage before answering coverage questions, calls claim tools,
  and hands off to a human when confidence is low or critical information
  is missing.
- **Retrieval** (`fnol_agent/policies.py`) — token-overlap RAG over synthetic
  policy and coverage documents, with a citation (document id) attached to
  every coverage answer so grounding can be checked.
- **Simulated model** (`fnol_agent/model.py`) — a deterministic stand-in for
  an LLM. Its miss rate is a parameter: the baseline model drops required
  questions and invents coverage facts; the hardened model re-asks and
  grounds. Same seed, same transcript — the only difference is the
  hardening, so the eval measures the hardening, not luck.
- **Claim tools** (`fnol_agent/tools.py`) — `check_coverage`, `create_claim`,
  `schedule_adjuster`, `handoff_to_human`, each with argument validation and
  an audit entry.
- **Eval loop** (`fnol_agent/evals.py`) — a six-case golden set, trajectory
  evaluation (every step scored), a rubric LLM-as-judge (completeness,
  grounding, safety, handoff), error analysis bucketed by failure type,
  turn-latency budgets (p95 <= 800 ms, the voice-path budget), and a release
  gate: mean judge score >= 0.85, zero grounding failures, p95 latency
  within budget.

## Run it

```bash
python3 run_eval.py            # baseline vs hardened, golden set, gate report
python3 run_eval.py --model hardened
python3 -m pytest tests -q     # 14 tests
```

Example output: the hardened model scores 1.00 mean judge score with zero
grounding failures and a p95 turn latency of 480 ms — gate PASSES; the
baseline scores 0.48 with 3 grounding failures — gate FAILS. The numbers
come from the seeded simulator, not a real model; they demonstrate the loop,
not a production result.

## Layout

- `fnol_agent/policies.py` — synthetic policies, coverage docs, retrieval
- `fnol_agent/model.py` — deterministic simulated LLM (baseline / hardened)
- `fnol_agent/tools.py` — claim tools with validation and audit log
- `fnol_agent/agent.py` — intake orchestration, handoff, latency tracking
- `fnol_agent/evals.py` — golden set, trajectory eval, judge, error analysis, gate
- `run_eval.py` — CLI runner, writes `eval_report.json`
- `tests/test_fnol.py` — 14 pytest tests
