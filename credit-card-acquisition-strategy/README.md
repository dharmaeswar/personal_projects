# Credit Card Acquisition Strategy

A quantitative credit-strategy toolkit for consumer credit-card
acquisition programs — the work a Credit Card Risk Analyst does: develop
account approval strategies, assign initial credit lines, set risk-based
pricing, evaluate policy experiments (A/B tests), and monitor segment
performance and portfolio loss. Built for the Huntington Bank **Credit
Card Risk Analyst** role (Req R0078124, Chicago IL).

**All data is synthetic and seeded.** No real borrower, bank, or account
data is used, and nothing here is a claim about any real institution or
its portfolio.

## The problem

An acquisition strategy has to answer three questions for every
application — approve or decline, how much line to give, and what price
to charge — and then prove, after launch, that the book is performing
inside its loss target. A looser cutoff buys more accounts but also more
defaults; a challenger policy that looks good on approval rate can lose
money once losses are counted. This toolkit runs the whole loop on one
seeded portfolio so each decision is reproducible: strategy, experiment,
segment reporting, and a SQL reconciliation that fails on any gap.

## What it does

- **Synthetic portfolio** (`card_strategy/portfolio.py`) — 5,000 seeded
  applications (credit score, income, DTI, revolving utilisation, history
  length, delinquencies, inquiries) with a logistic default probability
  and a realised default. Same seed → same portfolio.
- **Approval strategy** (`card_strategy/strategy.py`) — score cutoff plus
  DTI and utilisation gates; initial credit line from income, capped by
  risk band (Prime $25,000 / Near-prime $12,000 / Subprime $5,000);
  risk-based APR by band (Prime 15.99% / Near-prime 20.99% /
  Subprime 25.99%); expected and realised 12-month net revenue per
  account (interest income less charge-offs at 85% LGD).
- **Policy experiments** (`card_strategy/experiments.py`) — champion vs
  challenger on the same book: approval rate, loss rate, average line,
  net revenue per approved account, with a two-proportion z-test
  (implemented from first principles). Rollout only when the challenger
  earns more expected net revenue per approved account AND its loss rate
  is not significantly higher at the 95% level.
- **Ongoing monitoring** (`card_strategy/monitoring.py`) — segment-level
  performance reporting: approval rate, loss rate, average line, and the
  P&L drivers (interest income, charge-offs, net revenue) per segment,
  with a loss-rate breach flag against the 3.0% target and approval-rate
  drift flags vs a baseline.
- **SQL reconciliation** (`card_strategy/sql_checks.py`) — the same
  segment aggregates computed in SQL (`GROUP BY` over SQLite) and
  compared with the Python report; any gap over $0.01 (money) or 1e-6
  (rates) is reported. The SQL mirrors SAS-style PROC SQL analysis;
  SQLite is used because SAS is not installed in this environment, and
  no SAS code is executed here.
- **Report** (`card_strategy/report.py`) — one call assembles the
  experiment, segment table, drift flags, reconciliation, and portfolio
  P&L into `strategy_report.txt` and `strategy_report.json`.

## Run it

```bash
pip install -r requirements.txt
PYTHONPATH=. python3 run_strategy.py   # prints the report, writes strategy_report.txt/.json
PYTHONPATH=. python3 -m pytest -q      # test suite
```

## Results (seeded demo, 5,000 synthetic applications, seed 42)

- Champion (cutoff 660): approval rate **61.8%**, loss rate **3.34%**,
  average line **$13,302.09**, expected net revenue **$695.67** per
  approved account.
- Challenger (cutoff 640, line factor 0.28): approval rate **71.2%**,
  loss rate **4.21%**, average line **$12,890.15**, expected net revenue
  **$680.69** per approved account — expected revenue gain **-$14.98**.
- Recommendation: **HOLD** — the challenger approves more accounts but
  does not earn more expected net revenue per approved account, so the
  extra losses are not worth it. The loss-rate difference is not
  significant at 95% (p = 0.062), but the revenue test fails first.
- Segment performance (champion): Prime 96.8% approved, loss 1.98%,
  net revenue $1,132,660.82; Near-prime 97.3% approved, loss 4.72%
  (**loss breach** vs the 3.0% target), net revenue $880,997.21;
  Subprime 0.0% approved — the 660 cutoff declines the whole band, so
  the challenger comparison flags a 25.91pp approval-rate move there.
- Portfolio P&L (champion): interest income $2,485,268.42, charge-offs
  $471,610.39, net revenue **$2,013,658.03**.
- SQL reconciliation: **0 gaps** — Python and SQL segment aggregates agree.
- Tests: **54 passed** (including the CLIP valuations module below).

## Honest limits (stated plainly)

- The portfolio is synthetic and seeded; default probabilities come from
  a logistic formula I wrote, not from a fitted model on real data.
- No SAS is executed: the SQL reconciliation runs on SQLite. The queries
  are plain SQL and would run unchanged against a SAS PROC SQL step.
- The challenger does not win on this seeded book — the report says HOLD
  rather than recommending a rollout the numbers do not support.
- Near-prime loss (4.72%) breaches the 3.0% target under the champion
  policy; that is a finding, not a fix — a real analyst would tighten
  the near-prime cutoff or price before the next cycle.

## Why this project is different from the others in the repo

- `deep-learning-credit-risk-validator` validates a credit-card default
  model (second-line model validation); `expected-credit-loss-validation`
  validates ECL staging and loss forecasts; `credit-policy-governance-monitor`
  runs governance checks over a corporate-card policy; `card-issuing-deal-pricing-model`
  prices commercial card-issuing deals (FP&A). None of them builds
  consumer-card **acquisition** strategy — approval cutoffs, initial
  credit lines, risk-based pricing, A/B policy experiments, and segment
  performance monitoring. This one does.

## ML evaluation (added Dec 11, 2026)

`card_strategy/ml_evaluation.py` runs the design-to-validation loop for a
Financial Services data-science role over the same seeded portfolio:
confusion matrix with precision/recall/F1 at a chosen threshold,
rank-based ROC AUC, calibration by score decile, a vintage backtest by
application cohort (predicted vs realised default rate), and risk-band
segment clusters. Standard library only; all data synthetic.

## Credit Line Increase Program (CLIP) valuations (added Dec 2026)

`card_strategy/clip_valuations.py` values credit-line increases on
existing accounts, the customer-management valuations work behind a
Credit Line Increase Program: eligibility gates (score, delinquencies,
utilisation, DTI), incremental revolving balance by segment, interest
income less expected charge-offs (PD x LGD), funding and servicing
cost, discounted to incremental NPV per account over 3 years. A
conservative policy (10% increase, $2,000 cap) is compared with an
aggressive policy (25%, $5,000 cap) on NPV per exposure dollar, with
segment NPV/exposure/expected-loss tables for monitoring.

Seeded demo (5,000 synthetic accounts, seed 42): 2,268 accounts are
CLIP-eligible. Conservative grants $2,892,690.54 exposure for
$220,244.43 NPV ($97.11/account, $0.0761 per exposure dollar);
aggressive grants $7,231,725.59 for $708,421.93 NPV ($312.36/account,
$0.0980 per exposure dollar) — recommendation AGGRESSIVE on NPV per
exposure dollar. Balance-response and cost assumptions are stated in
the module; all data is synthetic.
