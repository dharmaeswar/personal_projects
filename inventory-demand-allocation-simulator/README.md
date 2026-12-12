# Inventory–Demand Allocation Simulator

Updated Dec 12, 2026 for the Target — Sr Applied Data Scientist, Enterprise
Forecasting Engine role (Req R0000481491, Brooklyn Park MN hybrid/flex):
an enterprise forecasting layer was added
(`inventory_ds/enterprise_forecasting.py`, `run_enterprise_forecasting.py`) —
daily retail SKU demand with weekly/yearly seasonality, promotions, pricing
and holidays as demand drivers; leakage-safe lag/rolling features;
seasonal-naive, ridge and gradient-boosting models plus Croston/SBA for
intermittent SKUs (82.7% zero-demand days in the seeded demo); rolling-origin
backtests scoring WAPE, bias and MAE (gradient boosting WAPE 0.198 vs
seasonal-naive 0.395 on 9,600 SKU-days); and a multi-level aggregation
coherence check (category = sum of SKUs). Earlier modules are unchanged.

Originally built for a logistics-algorithms data-science role; updated Nov 25, 2026
for the Johnson & Johnson — Sr Scientist, Data Science role (Req R-111095), whose
Innovative Medicine Supply Chain DS/AI team works on operations research, machine
learning, statistics, time series and simulation for supply continuity and network
performance. Updated Dec 5, 2026 for the Target — Sr Applied Data Scientist,
Supply Chain Optimization role (Req R0000481613, Sunnyvale, CA), whose Supply Chain
and Logistics team uses operations research, simulation and machine learning for
inventory, distribution, fulfillment and planning decisions across SKUs and
distribution networks: a service-level / safety-stock planning layer was added
(`inventory_ds/service_levels.py`), and the README now frames the same pipeline
in retail supply-chain terms. Updated Dec 7, 2026 for the Rivian — Sr. Data
Scientist, Demand Planning (Forecasting & Execution) role (Req 35981, Irvine,
CA), whose demand plan needs statistical forecasting, reservation-to-order
conversion by customer cohort, unit-level price sensitivity by variant and
option, backtesting and production accuracy monitoring: a demand-planning
layer was added (`inventory_ds/demand_planning.py`, `run_demand_planning.py`)
— cohort conversion rates with Wilson intervals, a logistic conversion model
scored on later cohorts, per-variant log-log price elasticity, a
rolling-origin conversion backtest, and expected orders from open
reservations. Updated Dec 10, 2026 for the BD Data Analyst, Supply Chain Planning role (Franklin Lakes, NJ, posting 104369431312): a supply-planning KPI layer was added (`inventory_ds/supply_planning.py`) — OTIF with late/short root-cause buckets, backlog aging, inventory-accuracy scoring, allocation-escalation queue, data-cleansing alerts, and a KPI dashboard dict. The earlier modules are unchanged. It answers the core question: how do we put the right inventory in the
right places at the right times, and prove the sourcing policy works?

**Demo project. Synthetic data only.** Nothing here contacts Stitch Fix, a real
retailer, or a real fulfillment network, and no production deployment, customer use,
or real shipment history is claimed. All demand, inventory, cost and lead-time numbers
are generated from a fixed seed for demonstration.

## What it does

1. **Forecast** (`inventory_ds/forecast.py`) — weekly demand per style–region.
   Two explainable models: statsmodels Holt-Winters exponential smoothing and a
   scikit-learn Ridge regression on lag, trend and seasonality features. The report
   compares MAPE on a holdout and shows the Ridge coefficients so a non-technical
   reader can see *why* the forecast moves.
2. **Allocate** (`inventory_ds/allocate.py`) — matches on-hand inventory to forecast
   demand. A greedy cost-aware pass, then a `scipy.optimize.linprog` refinement that
   minimises shipping cost plus a stockout penalty, subject to FC capacity and
   on-hand inventory. Reports fill rate, unmet demand and cost per policy.
3. **Simulate** (`inventory_ds/simulate.py`) — Monte Carlo fulfillment simulation.
   Demand is drawn from the forecast distribution (hundreds of replications) and each
   sourcing policy is scored on fill rate, stockouts and cost, with percentile bands.
4. **A/B test** (`inventory_ds/ab_test.py`) — analyses a simulated experiment of the
   two sourcing policies: two-proportion test on fill rate, Welch's t-test on cost
   per order, confidence intervals, minimum detectable effect and a go / no-go
   recommendation.
5. **Optimize — LP/MILP layer** (`inventory_ds/optimize.py`, added Nov 25, 2026) —
   formulates the same allocation as a linear program and as a mixed-integer
   program with integer shipped units, solved with `scipy.optimize.milp` (HiGHS;
   the LP relaxation uses the same formulation with continuous units). Adds
   scenario analysis (shipping-cost ±20%, demand +10%, doubled stockout penalty,
   a lead-time penalty per day using a 1/3/5-day FC-to-region lead-time table) and
   one-at-a-time sensitivity analysis on the shipping-cost multiplier and the
   stockout penalty. The MILP optimum is benchmark-compared with the greedy and
   LP policies in the tests — the validation pattern of benchmark comparison,
   sensitivity/scenario analysis and regression testing.
6. **Service levels — safety stock & reorder points** (`inventory_ds/service_levels.py`,
   added Dec 5, 2026) — per style–region, safety stock = z × weekly demand SD ×
   √(lead time), reorder point = mean demand over lead time + safety stock, and
   expected shortage per cycle from the standard normal loss function. Evaluated
   at 90% / 95% / 98% cycle service levels; the recommended level per series is
   the one minimising holding cost ($0.50/unit/week) + expected stockout cost
   ($25/unmet unit), so the answer is a cost tradeoff, not simply the highest level.
7. **Demand planning — conversion & price sensitivity**
   (`inventory_ds/demand_planning.py`, added Dec 7, 2026) — reservation-to-order
   conversion by cohort with Wilson intervals; a logistic conversion model on
   log-price and variant, trained on early cohorts and scored on later ones;
   per-variant log-log price elasticity of reservation volume (trend and
   seasonality controlled); a rolling-origin backtest of the conversion model;
   and expected orders from still-open reservations weighted by their
   variant's conversion rate.
8. **Report** (`inventory_ds/report.py`, `run_analysis.py`) — runs the whole pipeline
   and writes charts (matplotlib) plus `report.md` under `output/`.

## Layout

- `inventory_ds/forecast.py` — Holt-Winters + Ridge demand forecasting, holdout MAPE.
- `inventory_ds/allocate.py` — greedy + LP allocation of inventory to forecast demand.
- `inventory_ds/simulate.py` — Monte Carlo fulfillment simulation across policies.
- `inventory_ds/ab_test.py` — A/B test statistics for the two sourcing policies.
- `inventory_ds/optimize.py` — LP/MILP formulation (scipy.optimize.milp), scenario and sensitivity analysis.
- `inventory_ds/service_levels.py` — safety stock, reorder points, expected shortage and cost-optimal service level per series.
- `inventory_ds/demand_planning.py` — cohort conversion (Wilson intervals),
  logistic conversion model, log-log price elasticity, conversion backtest,
  expected orders from open reservations.
- `inventory_ds/supply_planning.py` — OTIF, backlog aging, inventory accuracy, allocation escalations, data-cleansing alerts (Dec 10, 2026).
- `inventory_ds/report.py` — charts and the markdown summary report.
- `inventory_ds/data_gen.py` — deterministic synthetic data generator (seeded).
- `run_analysis.py` — CLI entry point: generate data, forecast, allocate, simulate, A/B test, report.
- `data/` — generated demand history and inventory snapshot (regenerated by the run).
- `tests/` — pytest tests for every module.

## Run it

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python run_analysis.py
.venv/bin/python run_demand_planning.py
.venv/bin/python -m pytest -q
```

## Results (seeded run)

- Forecast holdout sMAPE: Holt-Winters 0.092, Ridge 0.075 (Ridge wins on 7 of 12
  style–region series; the report picks the better model per series).
- LP allocation fills the same 91.8% of forecast demand as the greedy nearest-FC pass
  (inventory is the binding constraint at 92% stock cover) but at lower cost:
  $9,032.80/week vs $10,091.80/week, $5.74 vs $6.41 per filled unit.
- Monte Carlo (500 replications): fill rate 90.3%–93.6% (5th–95th percentile) for
  both policies; the LP policy's cost band sits ~$1,050/week below greedy.
- A/B test (4,000 orders per arm): fill-rate lift +2.85 pp, 95% CI (1.66, 4.04),
  p = 3e-06; cost per order $0.59 lower, p < 0.001. Recommendation: GO.
- MILP layer: integer shipped units match the LP relaxation on fill rate, with
  total cost within $100 of the LP optimum on the seeded data (the gap is the
  fractional-demand remainder carried as unmet); the scenario table shows unmet
  units rising when demand is scaled +10% against fixed on-hand stock.
- Service levels (Dec 5, 2026): at 95% the mean safety stock is 3.1 units per
  style–region (range 1.4–6.3) and the mean reorder point 23.5 units; expected
  shortage per cycle at 95% is 0.02–0.08 units. Mean total cost per series falls
  $3.44 → $2.54 → $2.28 as the service level rises 90% → 95% → 98%, so the
  cost-optimal level is 98% for all 12 series on the seeded data — the $25
  stockout penalty dominates the $0.50/unit/week holding cost. Total recommended
  cost is $27.40/week across all 12 series.
- Demand planning (Dec 7, 2026): 28,200 reservations over 52 cohorts, overall
  conversion 61.0%. Logistic conversion model, time-based holdout: accuracy
  0.610, AUC 0.582, log-price coefficient −1.71 (higher price converts less).
  Per-variant log-log elasticity: style_A −1.24 (R² 0.78), style_B −1.24
  (R² 0.65), style_C −0.93 (R² 0.70), style_D −0.80 (R² 0.43), all p < 0.001.
  Rolling-origin conversion backtest: mean absolute error 0.011 across 3 folds.
  Expected orders from 2,158 open reservations: 1,279 (95% range 1,230–1,327).
- Tests: 39 total (32 earlier + 7 new for the supply-planning KPI layer, verified Dec 10, 2026).
