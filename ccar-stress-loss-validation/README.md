# CCAR Stress-Loss Validation

A portfolio project for a Quantitative Model Validation role. It validates a
loan-portfolio stress-loss forecasting model the way a model-validation team
would: outcomes analysis, calibration, CCAR-style scenario analysis, and
ongoing monitoring.

**All data is synthetic and seeded.** No real borrower, bank, or regulatory
data is used, and nothing here is a claim about any real institution.

## What it validates

- **Champion model**: logistic-regression default forecaster, mapped to a
  loss-rate forecast via loss severity.
- **Challenger model**: linear regression directly on the observed loss rate.
- **Benchmark model**: historical average loss rate (no features).
- **Agency prepayment model validation** (new, Nov 2026): CPR/PSA prepayment
  speeds for a synthetic agency mortgage pool, rate-incentive sensitivity
  scenarios (+/-200bps), seasoning and burnout behaviour, monotonicity
  checks, and calibration by rate-incentive bucket.
- **Counterparty credit-risk exposure validation** (new, Nov 2026): Monte
  Carlo mark-to-market simulation for a synthetic book of 25 counterparties
  and 200 interest-rate swaps; Expected Exposure (EE) and PFE95 profiles,
  Effective EPE, EAD (alpha x Effective EPE), expected loss (EAD x PD x
  LGD), netting benefit (gross vs netted exposure), stressed EAD under a
  +200bp parallel rate shock, and a backtest of forecast EE against
  fresh-seed realised exposures with a PFE95 breach-rate check.
- **Macro-forecasting model validation** (new, Nov 2026): unemployment
  sensitivity (losses must rise with unemployment), forecast accuracy by
  expansion/recession regime, coefficient stability across origination
  vintages, and scenario reasonableness (severely adverse beats baseline
  every quarter).
- **Retail credit-loss forecasting validation** (new, Nov 2026): credit-card,
  auto and mortgage segments — outcomes analysis per segment, vintage loss
  curves by months-on-book (card losses peak at 13–24 months), CECL
  lifetime-loss coverage per segment, and unemployment sensitivity per
  segment (card steepest, mortgage shallowest).
- **Wholesale & small-business credit-loss forecasting validation**
  (new, Nov 2026): C&I, CRE and small-business segments — risk rating
  scorecard rank ordering (Gini per segment) and calibration by rating
  grade (exact binomial test per grade, so low-default grades with
  expected defaults below 1 are judged fairly instead of failing a
  fixed ratio band by construction), rating-migration stability (PSI),
  outcome analysis per segment, CECL lifetime-loss coverage, and
  unemployment sensitivity per segment (small business steepest).
- **VaR, hedging & cash-flow model validation** (new, Nov 2026): historic /
  parametric / Monte Carlo VaR and expected shortfall on a synthetic
  5-asset-class portfolio (equities, rates, credit, FX, commodities),
  Kupiec proportion-of-failures backtesting at 95% and 99%, delta-hedging
  effectiveness on simulated option paths, and cash-flow projection
  validation for a 1,000-loan amortising pool.
- **Independent validation of the retail credit-loss forecasting model**
  (new, Nov 2026): conceptual soundness (monotonicity of forecasts vs
  FICO, LTV and unemployment), assumption reasonableness (coefficient
  signs vs economic priors), data reliability (missing, duplicate and
  out-of-range checks), performance metrics per segment, implementation
  testing (independent re-implementation of the scoring pipeline),
  benchmarking (champion vs challenger vs benchmark), macro sensitivity
  (unemployment +2pp, GDP -2pp, HPI -10%, spread +100bp), monitoring
  effectiveness (PSI per input), and a findings log with severity ratings
  and escalation actions. One honest finding: the mortgage GDP coefficient
  is near zero with the wrong sign, flagged for the model owner.
- **Scoring execution optimization** (new, Nov 2026): row-wise vs
  single-batch vs chunked scoring benchmark for the champion loss
  forecaster, with measured rows/second and the fastest chunk size;
  chunked scores are verified identical to batch scores, so the
  optimization can never silently change a forecast.
- **Model deployment pipeline** (new, Nov 2026): staged execution pipeline
  (ingest -> score -> validate -> publish) for the champion loss forecaster,
  with score-range and batch-MAE validation gates so a broken model version
  can never publish; a versioned model registry with champion / challenger
  promotion gates (MAE gain vs hit-rate loss); and per-stage timings.
- **Credit underwriting & portfolio-management model validation**
  (new, Nov 2026): underwriting scorecard validation on 5,000 synthetic
  applications — score-band calibration (observed default falls
  monotonically with score), portfolio concentration (HHI on approved loan
  dollars by industry), manual-override review, and champion/challenger
  comparison by AUC on the approved book.
- **Outcomes analysis**: bias, MAE, RMSE, hit rate within a tolerance band,
  and calibration by predicted decile.
- **Scenario analysis**: baseline vs severely adverse CCAR-style macro paths
  over 9 quarters; stressed forecasts should rise under the adverse path.
- **PPNR model validation** (new, Dec 2026): pre-provision net revenue
  forecasting (net interest income + noninterest income - noninterest
  expense) under baseline / adverse / severely adverse 9-quarter paths,
  component sensitivity to unemployment, out-of-sample backtesting with a
  95% prediction interval, benchmarking against a naive-mean challenger,
  and an SR 11-7-style documentation pack (purpose, methodology, data and
  limitations, validation results, findings).
- **Loan modeling framework** (new, Dec 2026, `ccar_validation/loan_modeling.py`):
  segment-level (C&I, CRE, consumer mortgage, auto/other consumer) stock-flow
  PPNR loan forecasting for CCAR-style stress testing and BAU planning —
  total commitment, funded, unfunded, drawdown, attrition/runoff, prepayment
  and origination components over 9 quarters under BAU / baseline / adverse /
  severely adverse macro paths. Behavioural rates carry sign priors a
  validator would check (drawdown rises with unemployment, origination falls
  in stress, prepayment falls as yields rise); the identity
  commitment = funded + unfunded holds every quarter. Seeded demo: Q9 funded
  $73,325m (BAU) vs $64,371m (severely adverse), PPNR/quarter $1,198m vs
  $1,053m; 9-quarter originations $16,999m vs $6,823m; attrition-rate OLS
  backtest MAE 0.00073 vs 0.00191 naive. Five governance controls (identity,
  non-negative balances, stress origination/drawdown ordering, positive
  PPNR) all pass. Honest limits: parameters are illustrative, not estimated
  on real loan-level panel data; no credit-loss/CECL, deposit-beta or
  ALM/IRR modelling; scenario paths are illustrative, not Federal Reserve
  CCAR scenarios, and no SR 26-2 / MRM compliance is claimed.
- **Ongoing monitoring**: mean drift in basis points and Population Stability
  Index (PSI) per feature.

## How to run

```bash
pip install -r requirements.txt
python run_validation.py
```

This prints the validation report and writes it to `validation_report.txt`.

## Tests

```bash
PYTHONPATH=. python -m pytest -q
```

## Layout

- `ccar_validation/data.py` — seeded synthetic loan-portfolio generator
- `ccar_validation/macro.py` — macro-forecasting validation: unemployment
  sensitivity, regime accuracy, coefficient stability, scenario reasonableness
- `ccar_validation/prepayment.py` — agency prepayment model: CPR/PSA speeds,
  rate-incentive sensitivity, seasoning/burnout, calibration by incentive
- `ccar_validation/counterparty.py` — counterparty exposure validation:
  synthetic counterparty book, Monte Carlo MtM simulation, EE/PFE profiles,
  EAD, expected loss, netting benefit, stressed EAD, exposure backtest
- `ccar_validation/deployment.py` — model deployment pipeline: staged
  execution (ingest/score/validate/publish), validation gates, versioned
  model registry, champion/challenger promotion gate
- `ccar_validation/optimize.py` — scoring execution optimization:
  row-wise vs batch vs chunked scoring, measured throughput, best chunk
  size, score-equality check
- `ccar_validation/retail.py` — retail credit-loss forecasting validation:
  credit-card / auto / mortgage segments, vintage loss curves, CECL
  lifetime-loss coverage, unemployment sensitivity per segment
- `ccar_validation/independent.py` — independent validation of the retail
  credit-loss forecaster: conceptual soundness, assumption signs, data
  reliability, performance metrics, implementation replication,
  benchmarking, macro sensitivity, monitoring effectiveness, findings log
- `ccar_validation/wholesale.py` — wholesale & small-business credit-loss
  forecasting validation: C&I / CRE / small-business segments, risk rating
  scorecard Gini and calibration by grade (exact binomial test),
  rating-migration stability, outcome analysis, CECL lifetime-loss
  coverage, unemployment sensitivity per segment
- `ccar_validation/models.py` — champion / challenger / benchmark models
- `ccar_validation/backtest.py` — outcomes analysis metrics
- `ccar_validation/scenarios.py` — CCAR-style scenario paths and forecasts
- `ccar_validation/monitoring.py` — drift (bps) and PSI
- `ccar_validation/var_hedging.py` — VaR engine validation: historic,
  parametric and Monte Carlo VaR, expected shortfall, Kupiec backtest,
  delta-hedging effectiveness, cash-flow projection validation
- `ccar_validation/underwriting.py` — credit underwriting & portfolio
  validation: score-band calibration, concentration (HHI), override
  review, champion/challenger AUC comparison
- `ccar_validation/ppnr.py` — PPNR model validation: component regressions
  on macro drivers, baseline/adverse/severely adverse scenario forecasts,
  sensitivity, backtesting, benchmarking, SR 11-7-style documentation pack
- `ccar_validation/loan_modeling.py` — loan modeling framework: funded /
  unfunded / commitment, drawdown, attrition/runoff, prepayment and
  origination by segment; BAU + CCAR-style scenarios; PPNR contribution;
  governance controls and attrition backtest
- `ccar_validation/report.py` — plain-text validation report writer
- `run_validation.py` — CLI entry point
- `tests/` — pytest test suite
