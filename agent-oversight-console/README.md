# Agent Oversight Console

A full-stack product for overseeing long-running, fully autonomous agent work:
an agent runtime, backend services, and a dashboard that lets a person
oversee a large amount of the agent's work without reviewing every step.

Built for the **Anthropic — Product Engineer, Finetuning** role
(Greenhouse 5503755008): the team ships long-horizon Claude into real
organizations, and this console is the product surface for that work —
interfaces, agent runtime, backend services, instrumentation, and a readout
on usage. It maps directly onto the JD's representative projects: take a
workflow the agent runs on its own from concept to real users (with
instrumentation and a usage readout), build a way to oversee lots of agent
work without reviewing every step, and find why the agent gets stuck on long
tasks and ship fixes that measurably improve its success rate.

**All data is synthetic and local.** No real model, no real tools, no real
users, no production traffic. Nothing here is a claim about any real
company's systems.

## What it does

- **Agent runtime** (`oversight_console/runtime.py`) — runs long-horizon
  tasks (research brief, vendor onboarding, quarterly report) as sequences
  of tool-call steps. Each step can stall for one of four reasons
  (`ambiguous_instruction`, `tool_failure`, `context_loop`, `missing_data`);
  a stalled step is retried once with a clarification, and the task fails if
  the retry stalls too. Seeded, so runs are reproducible; latency and cost
  are recorded, not waited on.
- **Sampled oversight** (`oversight_console/oversight.py`) — reviews a 20%
  sample of a task's steps and estimates the true step error rate with a
  Wilson score interval. The report states the review work saved.
- **Stall diagnostics** (`oversight_console/diagnostics.py`) — aggregates
  stall reasons across runs to find the main failure mode, and compares
  success rates before and after a fix to measure whether the fix worked.
- **Instrumentation** (`oversight_console/metrics.py`) — usage readout:
  tasks run, success rate, total steps, latency, tokens, cost, per task.
- **Backend + dashboard** (`oversight_console/server.py`,
  `oversight_console/dashboard.html`) — standard-library HTTP service with
  a JSON API (`/api/tasks`, `/api/tasks/<id>`, `/api/metrics`,
  `/api/review/<id>`, `/api/diagnostics`) and a dashboard UI showing usage
  cards, task progress, the stall breakdown, and the sampled-review readout.
- **Task store** (`oversight_console/store.py`) — JSON-backed store for
  completed tasks.

## Run it

```bash
python run_console.py --seed 0 --tasks 30        # runs + writes the report
python run_console.py --seed 0 --tasks 30 --serve # also serves the dashboard
```

Then open http://127.0.0.1:8000. Tests: `python -m pytest -q` (24 tests).

## Results (seed 0, `python run_console.py --seed 0 --tasks 30`)

90 baseline tasks + 90 fixed tasks across the three templates:

| Run | Success rate |
| --- | --- |
| Baseline | 0.944 |
| With stall fix (clarified retry, halved stall rate) | 1.000 |

Improvement **+0.056**. Top stall reason in the baseline: **context_loop**,
3 of 5 stalls (60%). Sampled review of `research-brief-2`: 1 of 6 steps
reviewed, **83.3% of review work saved**, estimated error rate 95% CI
[0.0, 0.793] (true rate 0.0). Total simulated cost across all 180 runs:
**$16.7418**. Full numbers in `oversight_report.json` /
`oversight_report.txt`.

## Honesty limits

- The agent, its tools, and its stalls are simulated with seeded random
  numbers — the console demonstrates the product surface and the
  measurement loop, not a real agent's behaviour.
- The "fix" is a simulated halving of stall probability, not a real model
  or prompt change; the measured improvement is an improvement in the
  simulation, reported as such.
- The sampled-review interval is wide on a 6-step task (1 step reviewed);
  the README reports the interval instead of hiding it.
- No real LLM API is called; no external services or credentials are used.
