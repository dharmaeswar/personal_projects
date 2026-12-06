# Commercial AI Prompt Experimentation Pipeline

Prompt, context and harness engineering for US Commercial AI/ML — the loop
a Gilead IT AI/ML Data Engineering Specialist runs: a data-engineering
pipeline over commercial data, prompt-variant experiments against a
groundedness gate, and portfolio-level tracking and dashboards.

Built for the Gilead Sciences IT AI/ML Data Engineering Specialist role
(req R0055226-1, Raleigh NC).

**Honest note:** all products, prescribers, calls and figures are synthetic
and seeded (seed 42). No real Gilead data, no real prescriber or patient
data is used, and there are no live LLM or API calls: the generator is a
deterministic rule-based stand-in, so every experiment is reproducible
offline. A real LLM plugs into the same `generate()` interface, and its
drafts would go through the same groundedness checks and change gate.
This is a demo of the architecture and the evaluation, not a claim about
any real company's systems.

## The problem

A commercial AI assistant that drafts call summaries can sound convincing
while citing a figure that was never in the source data — a hallucinated
"projected uptake" that a rep then repeats to a prescriber. Prompt and
context choices decide whether that happens, and the choice has to be
proven with an experiment, not asserted: same calls, same scoring,
a statistical comparison, and a gate that blocks a variant that regresses
groundedness. Meanwhile the commercial data itself has to be ingested,
validated and reconciled, and the portfolio of AI/ML use cases needs
tracking and an executive dashboard.

## What it does

- **Data engineering pipeline** (`prompt_lab/seed.py`, `ingest.py`, `mart.py`) —
  seeds 6 products, 40 prescribers and 240 sales calls; ingests them into
  SQLite staging tables with quarantine checks (unknown HCP, unknown
  product, bad date, negative duration/samples are quarantined with a
  reason, never silently loaded); builds a call-activity mart by territory
  and product and reconciles staging vs mart totals.
- **Prompt / context / harness engineering** (`prompt_lab/standin.py`) —
  4 prompt variants (baseline, structured, few-shot, chain-of-thought) x
  3 context strategies (none, product, full). The baseline carries a seeded
  fault: it cites a "projected uptake of 87%" that no source fact supports.
- **LLM testing and experimentation** (`prompt_lab/experiments.py`) —
  every cell runs over the same 240 calls and is scored on groundedness
  (every cited number must appear in the source facts), key-fact coverage,
  action present, and length. The winner is compared against the baseline
  with a paired bootstrap 95% confidence interval (1,000 samples).
- **Change gate** (`prompt_lab/experiments.py`) — a variant ships only when
  it beats the baseline by at least 0.05 mean score AND does not regress
  groundedness.
- **Portfolio tracking and metrics** (`prompt_lab/metrics.py`, `report.py`) —
  an experiment registry (JSON) plus per-use-case metrics (call summaries,
  sample follow-ups, territory briefs) and an executive dashboard
  (`output/dashboard.md`) with a CSV export (`output/portfolio_metrics.csv`).

## Verified results

- **Tests:** 12 passed, 0 failed (`python -m pytest -q`).
- **Demo** (`python run_experiment.py`): loaded 6 products, 40 prescribers,
  240 calls, 0 quarantined; reconciliation all PASS (240 calls, 5,844 total
  minutes, 858 total samples, 0 orphan calls); 36 mart rows.
- **Experiment (12 cells x 240 calls):** baseline mean score 0.5000 with
  grounded rate 0.0000 (every baseline summary cites the unsupported 87%
  figure); structured, few-shot and chain-of-thought variants all score
  1.0000 with grounded rate 1.0000. The baseline also drops to 0.4031 when
  product context is supplied but not used — context only helps if the
  prompt actually uses it.
- **Change gate:** winner **structured / full** — mean gain 0.5 over
  baseline, 95% CI [0.5, 0.5], gate **PASS**.
- **Portfolio:** all 3 use cases mean 1.0000, grounded 1.0000, gate PASS.

## Honest limits (stated in the code and here)

- The generator is a deterministic stand-in, not a hosted LLM: the three
  engineered variants score a perfect 1.0 because their rules always cite
  source facts. A real model would show real variance, and the bootstrap CI
  and gate exist for exactly that case.
- Synthetic data only; the database, registry and dashboard are local
  stand-ins — no live AWS calls, no real model deployment, no production
  traffic, and no claim about any real company's systems.
- The project demonstrates prompt experimentation, data engineering and
  portfolio tracking for this role. It is NOT claimed as job experience —
  LLM testing / prompt engineering by name and the 5+ years asked for stay
  gaps (see the application package NOTES.md).

## Run it

```bash
python3 run_experiment.py        # seed -> ingest -> mart -> experiment -> dashboard
python -m pytest -q              # 12 tests
```

Outputs land in `output/`: `commercial_ai.db`, `dashboard.md`,
`portfolio_metrics.csv`, `mart_call_activity.json`, `experiment_registry.json`.
