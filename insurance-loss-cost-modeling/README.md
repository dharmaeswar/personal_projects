# Insurance Loss-Cost Modeling

Predictive modeling for a personal-insurance book: which policies will
cost the most, and by how much. Built for the **Liberty Mutual
Analyst I, Data Science** role (Plano TX, req 618521113370) — the JD's
modeling list, point for point: GLMs, gradient-boosted trees, random
forest, clustering, a neural network, Airflow-style pipelines and
MLflow-style experiment tracking, in Python and SQL-ready pandas.

**All data is synthetic and seeded (seed 42).** No real policyholder,
policy, claim or insurer data is used, and nothing here is a claim
about any real book of business.

## The problem

A pricing team cannot price what it cannot predict. Loss cost —
expected claim dollars per unit of exposure — is noisy: most policies
have no claim, a few have very expensive ones. The project covers the
full modeling loop on 2,400 synthetic policy-years: dataset creation,
feature engineering, a GLM baseline plus three challengers, statistical
diagnostics, risk-segment clustering, and a plain-language summary for
non-technical audiences.

## What it does

- **Synthetic book** (`insurance_loss_cost/data.py`) — 2,400 policies
  across 2023–2025 with rating factors (territory, driver age band,
  vehicle class, credit tier, prior claims, mileage, exposure). Claim
  counts are Poisson with a log-linear risk score; severity is Gamma.
  Seeded, so every run is reproducible.
- **Feature engineering** (`features.py`) — one-hot rating factors,
  log mileage, a prior-claims × territory interaction, and a
  policy-year train/test split (train 2023–2024, test 2025), so no
  future year leaks into training.
- **GLM baseline** (`models.py`) — Tweedie GLM (power 1.5) for loss
  cost, plus a Poisson frequency GLM and a Gamma severity GLM for the
  pricing view. Features are scaled first so the solver converges.
- **Challengers** (`models.py`) — random forest, histogram gradient
  boosting (the sklearn implementation of the gradient-boosted-trees
  family LightGBM belongs to), and a small MLP neural network on
  scaled features. One shared fit/predict interface, so the comparison
  is apples-to-apples.
- **Risk segments** (`models.py`) — k-means over the rating factors;
  each segment reports its observed loss cost for underwriters.
- **Diagnostics** (`diagnostics.py`) — RMSE, MAE, normalized Gini,
  calibration by predicted decile, top-decile lift, and Population
  Stability Index drift between train and test.
- **Experiment tracking** (`tracking.py`) — MLflow-style run log
  (`experiments/runs.jsonl`): parameters, metrics and dataset
  fingerprint per run, with best-run selection.
- **Pipeline** (`pipeline.py`) — Airflow-style DAG: ingest →
  build_features → train_models → diagnose → write_report, in
  dependency order with one retry per task and a run manifest.
- **Report** (`report.py`) — plain-language summary for business
  partners: best model, error by model, segment costs, and what the
  numbers do not prove.
- **CI** (`.github/workflows/ci.yml`) — GitHub Actions: install,
  pytest, demo run.

## Results (seeded, reproducible — `python run_demo.py`)

```
Policies scored: 833 (test year 2025)
Best model (lowest test RMSE): tweedie-glm

Test-set error by model (RMSE, dollars of loss cost):
  - tweedie-glm: RMSE $2,976, MAE $1,454, Gini 0.306, top-decile lift 2.02x
  - random-forest: RMSE $3,189, MAE $1,663, Gini 0.187, top-decile lift 1.96x
  - hist-gradient-boosting: RMSE $3,139, MAE $1,599, Gini 0.171, top-decile lift 1.60x
  - mlp-neural-net: RMSE $2,976, MAE $1,520, Gini 0.277, top-decile lift 2.09x

Risk segments (k-means, cheapest to most expensive):
  - Segment 0: 500 policies, average loss cost $492
  - Segment 3: 474 policies, average loss cost $892
  - Segment 2: 357 policies, average loss cost $975
  - Segment 1: 236 policies, average loss cost $1,763

Frequency GLM RMSE: 0.4815 claims per exposure
Severity GLM RMSE: $3,795 per claim
PSI (log mileage, train vs test): 0.0232 (flag above 0.20)
```

The honest read: the Tweedie GLM wins on RMSE and Gini here — on a
small synthetic book, a well-specified GLM beats the trees. The trees
still rank well (Gini 0.17–0.19, top-decile lift ~2x), and the neural
net ties the GLM. That is the result the diagnostics support, not a
claim that trees always win.

## Run it

```bash
pip install -r requirements.txt
PYTHONPATH=. pytest -q            # 29 tests
PYTHONPATH=. python run_demo.py   # full pipeline, prints the summary
```

## How it differs from the other projects in this repo

- `genai-insurance-analytics-pipeline` is an insurance analytics
  pipeline with regression and clustering, but GenAI-facing; this is
  the pricing-modeling core (GLM + GBM + RF + neural net + tracking).
- `sb-credit-underwriting-validator` validates a credit model with a
  gradient-boosting challenger; this is an insurance loss-cost model
  built to be priced from, not a validator.
- `mlops-production-platform` is MLOps infrastructure (registry,
  serving, CI/CD); this is the model itself, with tracking and a DAG
  as supporting pieces.

## Honest limits

- LightGBM, H2O and polars are named in the JD; this project runs on
  scikit-learn and pandas, with histogram gradient boosting standing
  in for the LightGBM family and a documented swap-in point. No
  production LightGBM/H2O/polars run is claimed.
- Airflow and MLflow are mirrored locally (DAG runner, JSON run log),
  not run on real Airflow/MLflow servers.
- The data is synthetic: effects are planted, so the models recover
  known structure rather than discovering real-world signal.

## Actuarial pricing-support toolkit (added Dec 2026)

`insurance_loss_cost/actuarial_toolkit.py` adds the tooling around
pricing and forecasting that an actuarial/underwriting team runs:
SQL transform and validation of exposure/premium/claims extracts
(segment loss ratio and loss cost, duplicate and outlier findings),
log-linear loss-trend forecasting, indicated rate change versus a
target loss ratio, Excel-ready CSV export, and a generated VBA
refresh macro for the pricing sheet. 8 new tests in
`tests/test_actuarial_toolkit.py` (standard library only). Synthetic
data; no actuarial exam or credential claim.

## Strategy & operations scenario model (`insurance_loss_cost/strategy_ops.py`)

Added for strategy/operations rotational work: frame a pricing, growth
or operations question, build the model from scratch, and rank the
recommendations. `evaluate` turns quotes, bind rate, premium, loss and
expense ratios and acquisition cost into policies, earned premium,
combined ratio and underwriting profit; `rank` orders scenarios against
a baseline and refuses to recommend any with combined ratio at or above
1.0; `sensitivity` runs one-way sensitivities; `funnel_bottleneck`
names the weakest funnel step. Run `python run_strategy_ops.py`.
Synthetic inputs only; 7 tests in `tests/test_strategy_ops.py`.
