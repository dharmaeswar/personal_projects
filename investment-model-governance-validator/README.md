# Investment Model Governance Validator

Validates the investment models a second-line Model Risk Management team
oversees — alpha/signal models, portfolio construction and optimisation,
risk models, trading and asset-allocation models, and AI/ML-enabled
investment workflows — the way an independent reviewer would: effective
challenge, outcomes analysis, backtesting, and governance of the model
inventory.

**All data is synthetic and seeded.** No real Vanguard, market, or client
data is used, and nothing here is a claim about any real institution.

## What it validates

- **Alpha / signal models** (`signals.py`): Pearson and Spearman
  information coefficient, IC decay across 1d/5d/20d horizons, signal
  turnover, hit rate, and information ratio.
- **Portfolio construction** (`portfolio.py`): long-only minimum-variance
  optimisation with per-name caps (projected-gradient solver, NumPy
  only), volatility vs equal weight, Sharpe ratio, Herfindahl
  concentration, and a pass/fail effective-challenge checklist.
- **Risk models** (`risk.py`): historical VaR and expected shortfall,
  exception counting, the Kupiec proportion-of-failures test, and the
  Christoffersen independence test for clustered breaches.
- **Asset allocation** (`allocation.py`): risk-parity weights, risk
  contributions, diversification ratio, and maximum drawdown.
- **Model governance** (`governance.py`): a model-inventory register with
  lifecycle stages, validation cadence by risk tier, governance-gap
  detection (overdue validation, missing owner, High findings in use),
  an eight-point effective-challenge checklist, and an SR 11-7-style
  validation report with an overall opinion.
- **Model Risk & AI governance** (`ai_governance.py`, new Dec 2026): AI
  risk assessments that score a use case on data sensitivity, decision
  autonomy, human oversight, vendor dependency, explainability and
  business impact into Low / Medium / High / Critical tiers with the
  controls each tier requires; third-party risk assessments for
  externally sourced models (five-item vendor due-diligence checklist,
  vendor risk rating, remediation issues); findings tracking through
  remediation submission, retest and closure with overdue detection;
  and the semi-annual model-inventory certification that blocks sign-off
  until every record has an owner, a current validation and no open High
  finding in use.
- **MRM engagement execution** (`engagement.py`, new Dec 2026): runs one
  independent validation engagement end to end — a validation plan built
  from the model's type (credit, market, forecasting, AI/ML) and risk
  tier, with the effective-challenge activities each tier requires
  across conceptual soundness, data quality and controls, outcomes
  analysis, implementation verification, and use and approvals; model
  limitations recorded with remediation actions, owners and due dates,
  monitored for overdue remediation; and a plain-text validation report
  (scope and coverage by area, limitations, overall conclusion) in the
  structure a client's model approval function, audit and regulators
  expect.

- **AI pipeline governance** (`ai_pipeline_governance.py`, new Dec 2026
  for the Lockheed Martin AI Governance Tech Team role): turns high-level
  AI ethics principles (fairness, transparency, accountability,
  robustness, privacy) into enforceable, automated checkpoints inside
  the development pipeline — 14 checkpoints across the data, training,
  validation, deployment and monitoring stages, each tracing to one
  principle. A checkpoint passes only on evidence: a missing check, an
  unrecorded version or a broken lineage link fails, never silently
  passes. Each stage ends in a governance validation tollgate that a
  model passes only when every required checkpoint for the stage passes
  (optional checkpoints are reported, not blocking), and
  `tollgate_kpis` tracks operationalisation KPIs — the share of models
  passing all tollgates, mean time-to-compliance, and pass rates per
  principle and per stage. Model versions carry their dataset version
  and lineage chain, and `check_lineage` flags any link that does not
  resolve to a known version.

## How it differs from the other validation projects in this repo

- `cross-asset-model-validation-suite` checks pricing-model invariants
  (parities, no-arbitrage bounds) for rates, FX and equity models.
- `model-validation-toolkit` is a generic outcomes/sensitivity/drift
  toolkit.
- `fraud-model-validation` and `ccar-stress-loss-validation` validate
  credit and fraud scoring models.
- This project is the only one that validates **investment** models —
  alpha signals, portfolio optimisers, VaR backtests, asset allocation —
  and the **governance** layer around them (inventory, lifecycle,
  validation cadence, effective challenge, SR 11-7 reporting).

## Run the tests

```bash
pip install -r requirements.txt
PYTHONPATH=. pytest -q
```

## Run the full validation

```bash
PYTHONPATH=. python -m investment_governance --out validation_report.json
```

Writes `validation_report.json` with the signal, portfolio, risk,
allocation and governance results on seeded synthetic data.

