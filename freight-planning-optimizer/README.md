# Freight Planning Optimizer

An end-to-end freight planning and optimization service, built as the role
project for the **C.H. Robinson — Software Engineer III, Plan/Optimizer
team** application (Req R49767, Eden Prairie, MN). It builds the kind of
platform the posting describes: evaluate thousands of potential
transportation decisions while balancing cost, service, utilization,
capacity, and customer constraints, and turn them into actionable shipment
plans at scale.

**Demo project. Synthetic data only.** No real C.H. Robinson system, lane,
carrier, rate, or shipment data is involved. All carriers, lanes, costs,
and shipments are seeded demo values. Nothing here ran in production or at
any real company.

## The problem

Planners need to answer: *what is the optimal way to move freight through
my network?* Each shipment has an origin, destination, weight, service
level, and hazmat flag; each carrier option has a lane, cost per mile,
transit time, capacity, and service levels. A good plan must respect hard
constraints (lane, service level, capacity, hazmat, transit time for
expedited freight) while trading off cost against speed and trailer
utilization — and a plan with shipments that cannot be served must say so
plainly instead of forcing them onto a bad option.

## What it does

- **Rules engine** (`freight_optimizer/rules.py`) — five named, testable
  checks (lane, service level, capacity, hazmat, expedited transit). The
  optimizer only scores options that pass every rule, and each rejection
  carries the rule name so planners see why an option was skipped.
- **Optimizer** (`freight_optimizer/optimizer.py`) — heaviest shipments
  claim capacity first; each eligible option is scored on a documented
  weighted tradeoff (55% cost, 25% transit, 20% utilization) normalized
  against the best eligible option. Outputs total cost, average
  utilization, and a service score (share of expedited shipments on
  2-day-or-faster options). Unassignable shipments are listed, not forced.
- **Workflow orchestration** (`freight_optimizer/workflow.py`) — plan
  lifecycle DRAFT → VALIDATED → APPROVED → EXECUTED with gates: a plan
  cannot validate with no assignments and cannot approve while shipments
  are unassigned.
- **Event-driven integration** (`freight_optimizer/workflow.py`) — an
  append-only event log with subscribers; every plan change publishes an
  event, the audit trail an enterprise planning platform needs.
- **REST API** (`freight_optimizer/api.py`, Python standard library only) —
  create/list/get plans, validate/approve/execute transitions, per-plan
  event history, `/health`, and Prometheus-style `/metrics` counters.

## Run it

```bash
python run_demo.py        # builds a 6-shipment demo plan, validates and approves it
python run_service.py     # API on http://127.0.0.1:8080
pytest -q                 # 16 tests
```

Demo result (seeded data): 6 shipments assigned across 3 carrier options,
total cost $10,127.50, average utilization 0.29, service score 1.00.

## Design notes

- Standard library only for the service itself; pytest only for tests.
- The optimizer is deliberately greedy and explainable (score weights are
  constants in `optimizer.py`), the same way a planning team would start
  before plugging in a heavier solver — the interfaces (rules, scoring,
  workflow gates) are the seams where an optimization engine or an
  AI/LLM-assisted planner would attach.
- No cloud service is called; the API and event log run in memory, so the
  demo runs anywhere.

## Task-graph planner (Multiply Labs — Software Engineer, Planning)

Added Dec 19, 2026 for the Multiply Labs Software Engineer, Planning
application (Lever 09a94738-a6cc-443a-82c3-b878d0e1d198). The posting's
planner schedules robot moves and process steps inside strict timing
windows, validates plans for timing errors and collisions, and
replans after errors. This module models that shape with synthetic
tasks only — no robot, simulator, PDDL, OR-Tools CP-SAT, or real
manufacturing process is used or claimed:

- **Planning model** (`freight_optimizer/task_graph_planner.py`) — a
  process becomes a task DAG: duration, shared resource, predecessors,
  earliest start, and a strict latest-finish timing window per task.
  Cycles, duplicate ids, and unknown predecessors are rejected by name.
- **Heuristic graph search** — greedy list scheduling guided by
  critical-path length (longest remaining chain first), one task per
  resource at a time; a task that cannot meet its timing window is
  placed and reported infeasible in plain words, never hidden.
- **Validator** — an independent check of precedence, resource
  collisions, timing windows, and real durations, returning plain-
  language violations; an empty list means the plan passes this model.
- **Replanning** — completed work is frozen at its observed times, a
  delayed step pushes its finish out, the rest is rescheduled around
  it, and the tasks whose start moved are listed for review.

Tests: `tests/test_task_graph_planner.py` (12 tests; full suite 28).
