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

Updated Dec 15, 2026 for **Palantir — Full Stack Software Engineer,
Sovereign AI Platform (Lever 8ed92b23, New York)**: new module
`oversight_console/sovereign_ai.py` is the platform-admin core behind
the Sovereign AI UI — a model/agent registry (version, modality,
data residency, classification), deny-by-default access policy
(role + clearance + residency checked before invocation), multimodal
asset records (image/audio/map/video/satellite with retention),
invocation monitoring with error-rate and p95-latency alerts, an
audit trail, and a JSON dashboard payload served at `GET
/api/sovereign`. Synthetic seeded data only; no real models.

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
- **Risk discovery** (`oversight_console/discovery.py`, new Dec 9, 2026
  for the OpenAI Risk Discovery Analyst, Agentic Risks role) — finds what
  stall-only monitoring misses: near-miss detection (completed steps that
  only finished after a retry), weak-signal ranking of (tool, stall-reason)
  clusters with z-scores against the overall near-miss rate, Wilson-interval
  scale estimates from a sampled review of monitoring-cleared steps, and
  early warning from near-miss rates across ordered run windows with a
  trend slope and one-window forecast. `runtime.py` keeps the stall reason
  on recovered steps (`near_miss_reason`) so near-misses stay attributable.
- **Instrumentation** (`oversight_console/metrics.py`) — usage readout:
  tasks run, success rate, total steps, latency, tokens, cost, per task.
- **Backend + dashboard** (`oversight_console/server.py`,
  `oversight_console/dashboard.html`) — standard-library HTTP service with
  a JSON API (`/api/tasks`, `/api/tasks/<id>`, `/api/metrics`,
  `/api/review/<id>`, `/api/diagnostics`) and a dashboard UI showing usage
  cards, task progress, the stall breakdown, and the sampled-review readout.
- **Task store** (`oversight_console/store.py`) — JSON-backed store for
  completed tasks.

- **Quantitative risk assessment** (`oversight_console/risk_assessment.py`,
  new Dec 9, 2026 for the OpenAI Quantitative Intelligence Analyst,
  Agentic Risks role) — turns the console's agent traces into the numbers
  an intelligence analyst needs: severity-weighted risk scores per risk
  type (misalignment, adversarial misuse, multi-agent systems), trend
  slopes and baseline z-scores with emerging-risk flags, log-linear
  growth estimates with 3-month projections, precision/recall/coverage
  evaluation of a detection method, and a threat-model builder that
  turns a safety question into a testable hypothesis with a falsifier.
  `run_risk_assessment.py` runs it over 12 months of seeded synthetic
  case counts (multi-agent failures drift up x2.2 from month 9) and
  writes `risk_assessment_report.json` / `.txt`.

## Run it

```bash
python run_console.py --seed 0 --tasks 30        # runs + writes the report
python run_console.py --seed 0 --tasks 30 --serve # also serves the dashboard
```

Then open http://127.0.0.1:8000. Tests: `python -m pytest -q` (32 tests).

Risk discovery demo (seed 0, 90 baseline tasks, 495 steps,
`discovery.discovery_report`): monitoring flags 5 stalls but misses 69
near-misses — 6.8% coverage of failure-adjacent steps. Top weak signal:
`read_doc` / `missing_data`, 11 near-misses, 0.183 rate vs 0.141 baseline
(z 0.95), estimated total 1–19, recommendation monitor.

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

## Reasoning transparency audit (Dec 10, 2026 — Cisco AI Safety & Reasoning Engineer 2029567)

`oversight_console/reasoning_transparency.py` checks whether a model's
stated confidence matches a probe read from its internal signal. A small
logistic probe is trained by gradient descent on synthetic latent
activation vectors, then held-out cases are audited for stated-vs-internal
divergence across adversarial categories — sycophancy, deception,
misalignment, coordination risk — plus benign controls. The report gives
precision, recall, false-positive rate, per-category flag rates, and the
probe's memory/FLOP budget for running alongside inference, with stated
limitations. All activations are synthetic and seeded; no real transformer,
real activations, RLHF/RLAIF training, or mechanistic-interpretability
result is claimed. Run `python3 run_reasoning_transparency.py`; 10 new
tests, 58 tests pass in total.
