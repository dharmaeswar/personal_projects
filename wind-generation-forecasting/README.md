# Wind Generation Forecasting

Gradient-boosting wind generation forecaster built for a Senior Data
Scientist role in load and renewable generation forecasting (NextEra
Energy, Req 99046). It develops, validates, backtests and deploys
wind, solar and load forecasting models from weather/NWP data, with a
primary focus on wind generation forecasting.

## What it does

- **Synthetic wind-farm data** (`wind_forecast/data.py`) — 180 days of
  hourly wind speed, temperature and direction, two NWP providers'
  24-hour-ahead wind forecasts (each with its own bias and noise),
  and generation from a standard turbine power curve (cut-in 3 m/s,
  rated 12 m/s, cut-out 25 m/s, 100 MW nameplate). A small share of
  SCADA telemetry rows go missing, as in real operations.
- **Feature engineering** (`wind_forecast/features.py`) — provider
  blend, wind-speed-cubed term, lagged and rolling NWP features,
  generation lag, cyclical hour/day encodings, provider spread as an
  uncertainty proxy.
- **Gradient-boosting model** (`wind_forecast/models.py`) — a
  HistGradientBoostingRegressor (same boosted-tree family as XGBoost /
  LightGBM) predicting hourly generation in MW, clipped to the
  physical [0, 100 MW] range, plus a 24-hour persistence baseline.
- **Provider blending** (`wind_forecast/blending.py`) — trailing-window
  bias correction per provider, accuracy-weighted blending, and
  fallback to the surviving provider when one feed is missing.
- **Expanding-window backtest** (`wind_forecast/backtest.py`) —
  walk-forward validation with no future data leaking into training.
- **Metrics** (`wind_forecast/metrics.py`) — MAE, RMSE, bias and
  forecast skill vs persistence.
- **Data quality & governance** (`wind_forecast/data_quality.py`) —
  completeness, physical-range, hourly-cadence and NWP provider
  agreement checks run before any modelling; rows failing hard rules
  are quarantined with a named reason, never silently dropped, and a
  plain-language report states what was kept, what was set aside and
  why. On the seeded 180-day feed: 4,272 of 4,320 rows clean, 48
  quarantined as missing SCADA telemetry (1.11%), all other checks pass.
- **Electricity load forecasting** (`wind_forecast/load.py`, added
  Dec 2026 for a utility Data Scientist role) — synthetic hourly
  system load for a utility territory: morning/evening peaks, lower
  weekends, heating demand below 15 C and cooling demand above
  22 C. Degree-day features, 24h/168h load lags and a 24h rolling
  mean feed the same gradient-boosting model and the same
  expanding-window backtest, so wind and load forecasts are
  comparable and combinable (net load = load minus wind generation).

## Results (seeded, reproducible)

```
Generated 4320 hourly rows, 48 SCADA gaps
Blended NWP wind MAE: 0.73 m/s (provider A: 0.92, provider B: 1.24)
Pooled: MAE 5.02 MW, RMSE 9.19 MW, bias +0.08 MW, skill vs persistence 0.799
```

11 weekly backtest folds: MAE 3.73–6.92 MW, skill vs persistence
0.709–0.834 in every fold. The blended NWP feed beats both raw
providers, and the model beats persistence by ~80% on MAE.

Load forecaster (same 180-day window, `run_load_forecast.py`):
14 weekly backtest folds, MAE 14.20–19.23 MW, skill vs persistence
0.407–0.611 in every fold. Pooled: MAE 16.88 MW, RMSE 20.96 MW,
bias −0.23 MW, skill vs persistence 0.518. Mean load is ~638 MW,
so pooled MAE is about 2.6% of mean load.

## CFE reporting (added Dec 2026 for a Microsoft CO+I Data and Applied Scientist role)

`wind_forecast/cfe_reporting.py` adds the reporting layer the role
owns: a single governed CFE and sustainability reporting suite over
the wind and load forecasts above. It joins hourly wind generation
and system load into a portfolio frame (wind, solar from a midday
bell, steady hydro, grid as the residual), then publishes monthly
figures a finance or legal reader can trace to source.

- **One definition, shared everywhere** — monthly CFE % is
  energy-weighted (total CFE MWh / total load MWh), never a mean of
  hourly percentages, and the same measure lives in the semantic
  model so two reports cannot disagree about what CFE % means.
- **Semantic model spec** (`semantic_model`) — a Power BI-style
  model definition: a `PortfolioHourly` fact table, a `Calendar`
  dimension, 7 shared measures (CFE %, Total Load MWh, Renewable
  MWh, Wind MWh, Solar MWh, Grid MWh, Coverage %), a daily 06:00
  refresh, and row-level-security plus lineage notes. It is a JSON
  spec, not a live Power BI file — this project has no Fabric or
  Power BI service to publish to.
- **Governance before publishing** (`cfe_quality_checks`) — every
  hour is checked for completeness, physical ranges, hourly
  cadence, and a reconciliation that wind + solar + hydro + grid
  equals load within 0.01 MW. Hours with missing SCADA telemetry
  stay missing end to end (no CFE figure is published for an hour
  whose generation is unknown); rows failing a hard rule are
  quarantined with a named reason, never silently dropped.
- **Plain-language report** (`cfe_report`) — monthly CFE % with
  wind / solar / grid MWh, coverage, and a reconciliation and
  lineage statement, written for non-technical readers.

Results on the seeded 180-day portfolio (`run_cfe_report.py`):

```
Portfolio: 4320 hourly rows, 48 quarantined, 0 missing hours
2026-01: CFE 9.7% (45,652 of 470,067 MWh); coverage 99.1%
2026-02: CFE 9.7% (40,897 of 423,332 MWh); coverage 98.7%
2026-03: CFE 9.7% (45,423 of 470,250 MWh); coverage 99.1%
2026-04: CFE 9.8% (44,478 of 454,658 MWh); coverage 98.6%
2026-05: CFE 9.7% (45,461 of 467,836 MWh); coverage 98.9%
2026-06: CFE 9.5% (41,477 of 438,345 MWh); coverage 99.0%
```

The 48 quarantined hours are the seeded SCADA gaps (1.11% of hours);
coverage is 98.6–99.1% per month. Every kept hour reconciles within
0.01 MW.

## Model monitoring & explainability (added Dec 2026 for an AbbVie Data Scientist, Forecasting AI/ML role)

`wind_forecast/monitoring.py` is the operations layer for a live
forecasting model: weekly accuracy windows, exception flags, and
plain-language explanations for non-technical forecasters.

- **Weekly monitoring** (`monitor`) — scores every week of
  out-of-sample predictions (MAE, RMSE, bias, skill vs persistence)
  against explicit limits (MAE 8 MW, |bias| 2 MW — about 1.6x normal
  accuracy on the seeded feed). A window breaching a limit becomes an
  exception with the breached metric and the next step: investigate the
  window, then escalate to a senior team member if the cause is a data
  feed fault or a model failure rather than weather noise.
- **Explainability** (`explain_worst_hours`) — for the largest-error
  hours, reports actual vs forecast, wind speed, and the two NWP
  providers' spread, in plain language: a wide spread means the input
  itself was uncertain; agreement means the miss sits with the model.
- **Audit-ready record** (`run_monitoring.py`) — writes
  `monitoring_report.json` with pooled metrics, every weekly window,
  exceptions, worst-hour explanations and the assumptions behind them.

Results on the seeded 180-day feed (`run_monitoring.py`): 14 weekly
windows, MAE 3.73–6.89 MW, bias within ±1.12 MW, skill vs persistence
0.708–0.839 in every window; **0 exceptions — status FIT FOR USE**.
Worst single hour: forecast 99.9 MW vs 41.2 MW actual, with the two
weather providers disagreeing by 1.59 m/s that hour.

## How to run

```bash
pip install -r requirements.txt
python -m pytest -q
python run_forecast.py
python run_load_forecast.py
python run_cfe_report.py
python run_monitoring.py
```

## Production notes (AWS)

The forecaster is structured for deployment as a scheduled job
(AWS Lambda or ECS on EKS) that pulls the latest NWP feeds and SCADA
telemetry, retrains on a rolling window, writes forecasts to S3 /
PostgreSQL, and monitors MAE, RMSE, bias and skill on a dashboard —
the same deploy-and-monitor loop the role asks for. No AWS resources
are provisioned by this project.

## Honest limits

- All data is synthetic and seeded; this is not production wind-farm
  experience, and the resume does not claim otherwise.
- The model uses scikit-learn's HistGradientBoostingRegressor because
  XGBoost / LightGBM are not installed in this sandbox; the code is
  written so swapping in either is a one-line estimator change.
- The power curve is a smooth cubic approximation; real turbines have
  hysteresis, icing and curtailment effects this model does not cover.
- Solar forecasting is not modelled here — the same pipeline (NWP
  features, blending, backtest) applies to it, but only wind
  generation and electricity load are implemented.
