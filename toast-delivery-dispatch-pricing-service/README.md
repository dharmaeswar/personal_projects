# Toast Delivery Dispatch & Pricing Service

A portfolio project for the **Software Engineer, Toast Delivery Services**
role (Toast, Greenhouse 8167216, Dec 4, 2026). It builds the delivery side
of a restaurant ordering product: price a delivery, match the best driver,
track the order in real time, and refund money correctly when things go
wrong — backend service plus REST API, end to end.

**Updated Dec 9, 2026** with a real-time matching platform module
(`delivery/matching.py`: latency-budgeted match decisions, ETA/load/idle/
ML-score blending, marketplace health, bottleneck zones, latency-first vs
fairness-first policy comparison) as the role project for the **Uber —
Software Engineer II, Matching Platform** application (job 304215, San
Francisco / Seattle / Sunnyvale, CA) — the same dispatching problem,
solved one request at a time under a latency budget instead of a whole
batch at once.

**Updated Dec 5, 2026** with a batch dispatch assignment optimizer
(`delivery/assignment.py`: exact Hungarian matching + a simulated-annealing
metaheuristic) as the role project for the **DoorDash Operations Research
Scientist** application (Greenhouse 8430275, Sunnyvale, CA) — the same
dispatching problem, solved for a whole batch of orders at once instead of
one order at a time.

**Updated Dec 13, 2026** with a pre-production order-bundling simulation
(`delivery/bundling_sim.py`) as the role project for the **Shipt — Data
Scientist-1 (R4371, San Francisco hybrid)** application: seeded Monte Carlo
over synthetic historical order distributions comparing bundling policies
(hold time, max bundle size) on Cost Per Package (CPP), Deliveries Per Hour
(DPH), door-to-door time and SLA breach rate, with an SLA ceiling that can
veto the cheapest policy. 30 replications: no-bundle CPP $11.52 / DPH 2.79
vs hold-15min/bundle-4 CPP $5.64 / DPH 4.58 at 1.2% SLA breach (60-min SLA);
hold-10/bundle-3 CPP $6.47, DPH 4.16, 0.6% breach. Synthetic only — no real
Shipt data, H3/geospatial, OR solver, RL or causal method is claimed.

**All data is synthetic and seeded.** No real restaurant, driver, guest, or
payment data is used, and nothing here is a claim about any real Toast
system or a production service.

## Problem statement

A tap on a phone has to become a hot meal at someone's door. The service
has to find a driver, price the delivery, and keep everyone honest about
where the food is right now — with a clock always running, a map that is
never perfect, and every decision showing up as a real person waiting on
dinner. Money movement has to be exactly right: delivery pricing through
refunds, where correctness is not negotiable.

## What it does

| Module | Delivery-team duty it maps to |
|---|---|
| `delivery/pricing.py` | **Delivery pricing** — base fee + per-mile + per-minute in integer cents, surge multiplier from the demand ratio (active orders / available drivers), free delivery over $35 |
| `delivery/dispatch.py` | **Driver matching** — eligible drivers only (online, under 3 active deliveries, within 15 km); score = 2×distance − 5×rating + 10×load, lowest wins, ties by driver id; ETA from distance + load |
| `delivery/assignment.py` | **Batch dispatch optimizer** — exact Hungarian min-cost bipartite matching (O(n³), rectangular matrices, `None` = ineligible pair, orders with no eligible driver listed unassigned); simulated-annealing metaheuristic for large batches (greedy start, swap/reassign moves, geometric cooling, seeded for reproducibility); `optimize_dispatch` picks exact below 12×12 and the metaheuristic above |
| `delivery/tracking.py` | **Real-time backbone** — strict status state machine (CREATED → QUOTED → ASSIGNED → PICKED_UP → EN_ROUTE → DELIVERED, CANCELLED only before pickup); every change publishes an event to an in-memory broker modelling enterprise messaging |
| `delivery/refunds.py` | **Money movement** — cancel before pickup refunds fee + food in full; after pickup refunds half the fee + full food; delivered orders refund only a named item issue; idempotency keys so a retried refund never pays twice |
| `delivery/service.py` | **Orchestration + persistence split** — orders live in a relational-style record (PostgreSQL model: exact money in integer cents); history lives in the ordered event log (DynamoDB model) |
| `delivery/bundling_sim.py` | **Bundling simulation** — seeded Monte Carlo of hold-time / max-bundle policies on synthetic order arrivals; CPP, DPH, door time, SLA breach; policy ranking with an SLA-ceiling veto |
| `delivery/server.py` | **REST API** — create order, quote, assign driver, advance status, refund, fetch order + event log; JSON errors (400 bad input, 404 unknown order, 409 no driver) |

## How to run

```bash
python3 run_demo.py
python3 -m delivery.server        # API on http://127.0.0.1:8080
python3 -m pytest -q              # 61 tests
```

## Demo run (seeded, reproducible)

- Quote for a 3.2-mile, $24.50 order: delivery fee **$4.43** at 1.0x surge,
  total **$28.93**; assigned driver DRV-1 (4.9 rating, 1.2 km away), ETA
  **17 min**; order walked to DELIVERED with **6 events** published.
- Cancelled order refunded **$21.44** (fee $3.44 + food $18.00); ledger
  total refunded **$21.44**.
- Batch dispatch of 3 orders across 3 drivers: exact Hungarian assignment
  pairs [(0, 0), (1, 1), (2, 2)] at total cost **17.4**, nothing unassigned.
- Real-time matching of 8 requests across 3 drivers: **8/8 matched** (rate
  1.00), avg ETA **4.5 min**, fairness spread **1**, bottleneck zone
  `downtown`; policy comparison — latency-first avg ETA 4.5 min vs
  fairness-first 6.25 min, both at match rate 1.00.

## Tests

`python3 -m pytest -q` — **61 tests pass**: pricing (6, incl. surge tiers
and the $35 free-delivery boundary), dispatch (6, incl. load beating
distance and offline/full-driver exclusion), service flow + refunds (9,
incl. half-fee after pickup and idempotent refunds), live HTTP API (3),
batch assignment (13, incl. Hungarian vs brute force, rectangular and
forbidden-pair cases, negative costs, simulated annealing reaching the
optimum, determinism for a seed, and auto solver selection), real-time
matching (14, incl. latency-budget truncation, ML-score and idle-time
effects, batch load updates, bottleneck zones, and policy comparison),
bundling simulation (10, incl. seeded reproducibility, CPP/DPH trade-off,
hold-time monotonicity, Monte Carlo percentiles, and the SLA veto).

## Honest limits

- **Standard library only** (Python 3.12, pytest for tests). No Kotlin,
  Java, PostgreSQL, DynamoDB, or real messaging broker is used here —
  those are gaps in the author's record and are not claimed. The
  relational/document store split and the event broker are in-memory
  models of those systems, named as such in the code.
- No real drivers, restaurants, maps, or payments are involved. ETAs are
  estimates from distance and load, not live traffic or GPS.
