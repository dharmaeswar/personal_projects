# Network Shipment Demand Forecast

An end-to-end enterprise data-science pipeline for a hub shipment
network, built for the FedEx **Sr Data Scientist** role
(Req P25-396611-1): turn vast, disparate data into descriptive,
predictive and prescriptive analytics that leadership can act on.

**All data is synthetic and seeded in code.** No real FedEx, customer,
or shipment data appears anywhere, and nothing here ran in production
or at any real company. Hubs mirror the three campuses in the posting
(Memphis, Dallas, Pittsburgh).

## The problem

Network planners need to know, two weeks out, how many shipments each
hub will handle — and whether staffed sort-hours cover it. The inputs
arrive as four disparate sources with their own schemas and quality
problems: daily shipment manifests per hub, weather, a holiday/peak
calendar, and fuel prices. Raw feeds cannot answer the question
directly: bad rows slip in, the same day is defined two ways in two
systems, and a single model that looks good on average fails in peak
season.

## What it does

1. **Integrate** (`demand_forecast/integrate.py`) — joins manifests to
   weather (hub + date), holidays and fuel (date). Bad rows are
   quarantined with a named reason (duplicate hub-date, negative
   shipments, missing parcels) instead of silently dropped or loaded.
   Demo: 1,093 hub-days integrated, 3 rows quarantined.
2. **Describe** — 34,296,133 shipments across 1,093 hub-days; peak day
   MEM 2025-12-16 with 97,223 shipments.
3. **Predict** (`demand_forecast/models.py`, `backtest.py`) — seasonal
   naive baseline, ridge regression, gradient boosting, and an
   inverse-MAPE-weighted ensemble, scored on a rolling-origin backtest
   (2 folds, expanding window, train on the past, test on the future).
4. **Prescribe** (`demand_forecast/prescribe.py`) — required sort-hours
   = forecast parcels / hub throughput; flags hub-days where required
   hours exceed staffed hours so planners add staff before the volume
   arrives.

## Results (demo run)

| Model | Backtest MAPE | Backtest RMSE |
|---|---|---|
| **Ensemble** | **15.97%** | 9,354 shipments |
| Seasonal naive | 16.45% | 11,354 shipments |
| Ridge | 17.54% | 9,349 shipments |
| Gradient boosting | 19.02% | 10,004 shipments |

The ensemble wins overall. The honest detail: gradient boosting is
best off-peak (6.09% MAPE) but worst in the December peak fold
(26.51%), because trees cannot extrapolate a surge they never saw;
ridge is the most stable model in peak season (20.67%). The ensemble
blends away that weakness. Backtest MAPEs are higher than a clean
off-peak slice because fold 2 covers the December peak — and because
the demo's two quarantined hub-days leave gaps in the lag features,
which is the real cost of bad source data.

Prescriptive output: 14 of 42 forecast hub-days need extra staffing;
worst shortfall MEM 2026-01-13, 4.2 hours short.

## Layout

- `demand_forecast/data.py` — synthetic data generation (seeded).
- `demand_forecast/integrate.py` — disparate-source join + quarantine.
- `demand_forecast/features.py` — lags, rolling means, calendar flags.
- `demand_forecast/models.py` — naive, ridge, gradient boosting, ensemble.
- `demand_forecast/backtest.py` — rolling-origin evaluation.
- `demand_forecast/prescribe.py` — sort-hour staffing plan.
- `demand_forecast/report.py` — plain-text leadership summary.
- `run_demo.py` — CLI entry point.
- `tests/` — 19 pytest tests.

## Run it

```bash
pip install -r requirements.txt
python run_demo.py
python -m pytest -q
```

Future weather is unknown, so the 14-day forecast sets
severe_weather to False and carries the last observed temperature and
fuel price — stated in the code, not hidden.
