# Rare-Event Failure Forecaster

Time-series models for short- and long-horizon failure prediction, built
for the Cosmic Labs **Member of Technical Staff, AI/ML Research** role
(Handshake 12088966, San Francisco, posted Dec 1, 2026): design and
implement time-series models for short and long-horizon failure
prediction, own the evaluation methodology, tackle rare-event prediction,
and build monitoring and alerting — with survival models, hazard
functions and quantitative-finance-style calibrated prediction as the
bonus areas.

**All data is synthetic and seeded.** No real equipment, company, or
telemetry data is used, and nothing here ran in production.

## The problem

Failures are rare — about 1% of 24-hour windows end in one — so accuracy
is meaningless (always predicting "no failure" scores ~99%) and a model
that ranks well can still be useless if its probabilities are wrong: an
alert that fires at "50% chance of failure" must mean 50%. The forecaster
covers the whole loop: windowed features from multivariate telemetry,
short-horizon (24h) and long-horizon (7d) classifiers, survival analysis
for time-to-failure, calibration so probabilities mean what they say,
walk-forward backtesting with no leakage, and drift + risk monitoring.

## What it does

- **Synthetic telemetry** (`failure_forecast/data.py`) — 40 units, hourly
  temperature, vibration, pressure and load; latent health drifts down
  and sensors shift as it falls; failure times spread across the window
  and some units are censored (still running at the end). 80,098 rows,
  30 failures, 24h base rate 0.94%.
- **Feature engineering** (`failure_forecast/features.py`) — trailing
  24-hour windows only (never future data): per-sensor mean, std, max,
  slope and last value, plus a heat × vibration interaction. 13,219
  windows, 21 features.
- **Failure models** (`failure_forecast/models.py`) — class-weighted
  logistic-regression baseline and a gradient-boosting classifier per
  horizon, from scikit-learn. No deep-learning framework is used: the
  custom architecture is the window design plus the survival model below.
- **Survival analysis** (`failure_forecast/survival.py`, from scratch in
  NumPy) — Kaplan–Meier survival curve, Nelson–Aalen cumulative hazard,
  and a Cox proportional-hazards model fit by gradient descent on the
  Breslow partial likelihood, with hazard ratios and Harrell's
  concordance index.
- **Calibration** (`failure_forecast/calibration.py`) — isotonic (or
  Platt/sigmoid) calibration on a held-out set, Brier score, expected
  calibration error (ECE) and a reliability table.
- **Evaluation** (`failure_forecast/metrics.py`) — PR-AUC (the headline
  metric for rare events), ROC-AUC, precision at 80% recall, Brier, and
  expanding-window walk-forward backtesting on time order.
- **Monitoring** (`failure_forecast/monitoring.py`) — Population Stability
  Index drift per feature (flags above 0.2) and risk alerts when a unit's
  calibrated failure probability crosses a threshold, with page/ticket
  severity.

## Results (seeded, reproducible — `python run_demo.py`)

```
Telemetry rows: 80,098  units: 40  failures: 30
24h failure base rate: 0.936%
Windows: 13,219  features: 21  24h positives: 127  7d positives: 847

[24h] boosted raw  PR-AUC 0.070  ROC-AUC 0.772  Brier 0.0386  ECE 0.040
[24h] boosted cal. PR-AUC 0.056  ROC-AUC 0.726  Brier 0.0254  ECE 0.016
[7d]  boosted raw  PR-AUC 0.244  ROC-AUC 0.680  Brier 0.2525  ECE 0.262
[7d]  boosted cal. PR-AUC 0.223  ROC-AUC 0.676  Brier 0.1169  ECE 0.072

Walk-forward backtest (24h, boosted):
  fold 1: PR-AUC 0.272  ROC-AUC 0.967  Brier 0.0066  n=3305
  fold 2: PR-AUC 0.053  ROC-AUC 0.872  Brier 0.0130  n=3305
  fold 3: PR-AUC 0.064  ROC-AUC 0.814  Brier 0.0285  n=3305

Kaplan-Meier: median survival 2127h  (30/40 units failed)
Cox model C-index: 0.880
```

Reading the numbers honestly: ranking is real but modest — 24h PR-AUC
0.070 against a 0.009 base rate, 7d PR-AUC 0.244 against a 0.064 base
rate — and fold-to-fold PR-AUC varies (0.272 / 0.053 / 0.064), which is
what rare events look like on small samples. Calibration is where the
gain is unambiguous: ECE falls from 0.040 to 0.016 (24h) and from 0.262
to 0.072 (7d), so the probabilities the alerts use are trustworthy.

## Layout

```
failure_forecast/
  data.py         synthetic telemetry + horizon labels
  features.py     trailing-window feature engineering
  models.py       logistic baseline + gradient boosting per horizon
  survival.py     Kaplan-Meier, Nelson-Aalen, Cox model (NumPy, from scratch)
  calibration.py  isotonic / Platt calibration, Brier, ECE, reliability table
  metrics.py      PR-AUC, ROC-AUC, precision@recall, walk-forward backtest
  monitoring.py   PSI drift checks, risk alerts, alert log
tests/
  test_failure_forecast.py   19 tests
run_demo.py       end-to-end run
```

## Run it

```bash
pip install -r requirements.txt
python -m pytest tests -q   # 19 passed
python run_demo.py
```

## Honest limits

- The data is synthetic; the models demonstrate the methodology, not
  performance on any real fleet. PR-AUC is modest and varies across
  backtest folds — the README reports the folds instead of hiding them.
- No PyTorch, JAX or TensorFlow is used here: the modelling is
  scikit-learn plus from-scratch NumPy survival analysis. Deep-learning
  framework fluency is a gap for this role (see the application notes),
  not something this project claims.
- Competing-risks analysis (a JD bonus) is not implemented: the synthetic
  data has a single failure mode, so there is nothing to compete. The
  Kaplan–Meier and Cox pieces are the single-event foundation it builds on.
