# Demand Funnel Simulation System

An end-to-end demand-planning simulation: a Monte Carlo model of the
customer funnel from reservation intake to delivery, built for a
Sr. Data Scientist, Demand Planning (Simulation & Data Systems) role.
It answers the planner's question: which invitation-metering plan delivers
the most vehicles this quarter without overloading end-of-quarter inventory?

**Demo project. Synthetic data only.** Nothing here contacts a real
automaker, a real reservation system, or real customer data. All
reservations, conversion rates and outcomes are generated from fixed seeds
for demonstration. No production deployment or real-world use is claimed.

## What it does

1. **Simulate the funnel** (`funnel_sim/funnel.py`) — discrete-event Monte
   Carlo over the full funnel at unit, configuration, location and date
   granularity: reservation intake, production-constrained invitation
   metering (weekly cap), invite-to-order conversion, order-to-vehicle
   matching, routing, and delivery. Seeded, so the same seed always gives
   the same run. `run_replications` repeats it across seeds and reports
   delivered-volume percentiles (p10 / p50 / p90).
2. **Run scenarios in parallel** (`funnel_sim/scenarios.py`) — named
   parameter sets executed in a process pool; results are plain dicts so
   they are machine-readable, and `rank_scenarios` orders them best-first.
3. **Search the scenario space** (`funnel_sim/optimize.py`) — a
   differential-evolution solver over the weekly invite cap and invite
   rate, maximizing delivered volume subject to an end-of-quarter
   inventory cap. State an objective; get back the plan worth pursuing.
4. **Validate against realized outcomes** (`funnel_sim/validate.py`) —
   compares simulated weekly deliveries with realized ones: MAPE, bias,
   and 80% prediction-interval coverage, with a pass/fail verdict.
5. **Agent-operable service layer** (`funnel_sim/service.py`) — clean
   interfaces for parameterizing and launching runs and returning
   machine-readable JSON, without reading code. `app.py` is the
   user-facing front-end (Streamlit): sliders for metering and conversion,
   one click to run a scenario, one click to search for the best plan.

## Run

```bash
pip install -r requirements.txt
python run_demo.py            # baseline vs solver search + validation
python -m pytest -q           # 29 tests
streamlit run app.py          # front-end
```

## Results (seeded, reproducible — 5,000 reservations, seed 42)

- Baseline single run: 4,931 invited, 3,043 ordered, 2,761 matched,
  **2,532 delivered**, 298 end-of-quarter inventory, 1.14 avg cycle weeks.
- 50 replications: delivered mean **2,512** (p10 2,473, p50 2,511, p90 2,552).
- Solver search (inventory cap 800): weekly invite cap **745**, invite
  rate **0.861** → **2,557 delivered**, 281 inventory, within cap.
- Validation vs a synthetic realized quarter: MAPE **0.0557**, bias
  +1.0/week — passed the 0.15 MAPE threshold.

## Honest limits (stated plainly)

- Synthetic data only; conversion rates are fixed assumptions, not fitted
  to real demand — the validation step compares simulation against a
  synthetic realized quarter, not real outcomes.
- Single-process Monte Carlo on one machine; parallel runs use a local
  process pool, not a distributed lakehouse (no live Spark, Databricks,
  Delta Lake or Airflow — those paths are modeled as module boundaries).
- No live external APIs or third-party data sources are integrated.
- The Streamlit front-end is a demo interface, not a production service
  with auth, persistence or multi-user support.
- No machine-learning forecast model is fitted here; the funnel consumes
  demand as given and models the planning system around it.
