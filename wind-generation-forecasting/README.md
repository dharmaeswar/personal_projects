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

## How to run

```bash
pip install -r requirements.txt
python -m pytest -q
python run_forecast.py
python run_load_forecast.py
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
