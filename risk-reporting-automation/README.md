# Risk Reporting Automation

A portfolio project for a Risk Reporting Associate role (CTC & Liquidity
Risk Reporting style). It automates the daily risk-reporting workflow
over synthetic positions and market-risk data: ingest, limit checks,
liquidity-stress scenarios, exception queue, and a sign-off checklist,
ending in a regulatory-style risk report as text and CSV files that
open in Excel.

**All data is synthetic and seeded.** No real positions, portfolios,
limits, or bank data are used, and nothing here is a claim about any
real company or its systems.

## What it does

- **Ingest** — 126 synthetic positions (120 seeded random rows plus
  planted cases) across 5 desks (Rates, FX, Credit, Secured Funding,
  Liquidity Management) and 4 risk types (VaR, DV01, Concentration,
  Liquidity Gap), loaded into SQLite (`sqlite3`, standard library only).
- **Limit checks** — exposures are aggregated per desk and risk type
  (20 limits) in both Python and SQL, and the two aggregates are
  reconciled. Status bands: BREACH at >= 100% utilisation, WARNING at
  >= 90%, OK below 90%.
- **Liquidity stress** — three scenarios (Baseline, Adverse, Severe)
  apply run-off rates to outflows and haircuts to liquid assets, and
  report the coverage ratio (liquid assets / stressed outflows). A
  ratio below 1.00 is a liquidity breach.
- **Exception queue** — limit breaches, stress breaches, and invalid
  source rows are queued most-severe-first for review instead of being
  dropped or silently included.
- **Sign-off checklist** — five control steps (breaches reviewed,
  stress reviewed, exceptions cleared or escalated, figures
  reconciled, report distributed) that must be signed before the
  report goes out.
- **Report outputs** — `reports/risk_report.txt` plus CSV files
  (`limit_breaches.csv`, `stress_results.csv`, `exceptions.csv`,
  `signoff_checklist.csv`) that open directly in Excel.

## FP&A: forecasting, planning and P&L analysis (added Dec 2026)

`risk_reporting/fpa.py` adds the forecasting and planning work a Senior
Financial Analyst — Reporting & Insights does, over synthetic quarterly
P&L data (8 quarters, 2024Q1–2025Q4, 4 business units: Stores, Online,
Supply Chain, Corporate; fixed seed, so every run is identical):

- **Quarterly forecast update** — same quarter last year x (1 + average
  year-on-year growth of the trailing quarters). 2026Q1 forecast: Stores
  $624.7m, Online $364.72m, Supply Chain $69.2m, Corporate $15.17m.
- **P&L queries** — `pl_query(unit, metric, quarter)` answers one metric
  for one unit and quarter (revenue, volume, average ticket, opex, gross
  profit at a stated 32% margin); unknown units, metrics or quarters
  raise an error instead of returning a silent zero.
- **Expense plans** — planned opex = base x (1 + volume growth) x
  (1 + rate change) + transportation cost, with every input an explicit
  assumption. Stores 2026Q1 plan: $134.61m from a $125.48m 2025Q4 base
  at +4% volume, +2% rate, +$1.5m transport.
- **Forecast accuracy and root cause** — 2025Q4 forecast vs actual has
  MAPE 5.18% across the 4 units. Largest miss: Stores came in -6.76%
  ($570.36m vs $611.68m forecast); variance decomposition (revenue =
  volume x rate) puts the whole -$41.32m on volume, rate $0.0m, so the
  root cause is VOLUME, not price. Online beat forecast +11.1%
  ($333.31m vs $300.02m), also a volume story (+$33.29m).
- **Business cases** — `build_business_case` returns payback, NPV at an
  8% discount rate, and leading vs final trigger metrics. Worked case:
  distribution cost automation, $6.0m investment, $3.0m annual benefit,
  3-year horizon: payback 2.0 years, NPV $1.73m; leading indicators are
  pilot adoption rate and unit cost per order, final indicators are
  annual opex saved and forecast accuracy (MAPE).
- **Commentary** — `commentary()` turns the accuracy and decomposition
  results into plain-language themes for leaders (largest miss, root
  cause per unit, overall MAPE).

Run output adds `reports/forecast.csv`, `reports/forecast_accuracy.csv`
and `reports/business_case.csv` (all open directly in Excel).

## AI-enabled monitoring (added Dec 2026)

`risk_reporting/ai_monitor.py` adds the automation a first-line risk
team runs over the daily report:

- **Anomaly detection** — 30 days of synthetic daily utilisation history
  (600 points: 5 desks x 4 risk types) is scanned per group with rolling
  z-scores (|z| >= 2.5, at least 5 prior days) plus a material-move rule
  (at least 10pp from the rolling mean), so ordinary noise never trips
  the monitor. It flags the planted Rates/VaR spike (day 24, 130%
  utilisation) and the FX/DV01 drop (day 18, 20% utilisation) and
  nothing else. A standard-deviation floor keeps a perfectly flat
  history responsive to a jump.
- **Automated exception triage** — every queued exception is classified
  (LIMIT_BREACH, LIQUIDITY_STRESS, DATA_QUALITY, OTHER) by keyword
  rules, given a priority (severity plus a bump when utilisation tops
  150%), and a recommended action, so the queue is worked in risk order.
- **Control metrics** — breach rate, warning count, open exceptions and
  stress breaches as key risk metrics for management reporting.

The methods are statistical and rule-based on purpose: every flag can
be traced to the numbers behind it. Run output adds
`reports/anomalies.csv` and `reports/triage.csv`.

## Credit Risk Review (CRR) reporting (added Dec 2026)

`risk_reporting/crr_review.py` adds the independent-review reporting a
Credit Risk Review team runs over a synthetic loan portfolio — the
second-line counterpart to the market-risk reporting above:

- **Loan portfolio** — 244 synthetic loans (240 seeded plus 4 planted
  defect rows) across 4 segments (Commercial Banking, Leveraged
  Lending, Commercial Real Estate, Consumer Credit) with borrower,
  facility type, committed / outstanding / exposure, collateral,
  risk rating (1–10), days past due, performance status and source
  system (Loan System A / B).
- **ETL with lineage** — segment labels are standardized, loans and
  reviews load into SQLite (`crr_loans`, `crr_reviews`), and a
  15-field lineage map traces every governed field from its source
  table (LOAN_MASTER, FACILITY, COLLATERAL, RISK_RATING, PERFORMANCE,
  CREDIT_REVIEW) to its target.
- **Data-quality controls** — 7 checks (loan-id uniqueness,
  non-negative exposure and collateral, rating present and in 1–10,
  outstanding within committed, reviews pointing at real loans,
  cycle days in 1–90). The run scores 42.9% (3/7 pass) because the
  planted defects fail 4 of the 7 checks: duplicate LN-0001
  (uniqueness), negative exposure LN-9001, missing rating LN-9002 and
  rating 14 on LN-9003 (rating check), and orphan review RV-9001
  pointing at missing loan LN-9999 (referential integrity). The
  failures are reported, not hidden.
- **Reconciliation** — Python aggregates by segment must match the SQL
  `GROUP BY` aggregates exactly (within 0.01); this run passes on all
  4 segments.
- **Portfolio monitoring** — total exposure $21,775.97m; watchlist
  share 31.21%; top-10 concentration 9.70%; HHI 57.3; exposure by
  segment and by risk rating.
- **Trend analysis** — 4 seeded quarters flag 3 emerging risks in
  2026Q4: CRE exposure up 16.2% quarter-on-quarter, watchlist share
  up 2.5pp to 10.4%, delinquency rate 3.4% above the 3.0% watch level.
- **Risk indicators** — 6 KRIs with thresholds: RED on watchlist share
  and data-quality score, AMBER on delinquency and downgrade rates,
  GREEN on top-10 concentration and HHI.
- **AI-enabled challenge notes** — a draft independent-challenge note
  cites only verified metrics; a validator checks every number in
  the draft against the metric values and found 0 invented numbers.
  The draft stays DRAFT until a named human reviewer signs it off —
  finalizing unsigned raises an error.

Run output adds `reports/crr_review.txt`, `crr_portfolio.csv`,
`crr_kri.csv`, `crr_data_quality.csv` and `crr_lineage.csv`.

## Regulatory report production — FRB / FFIEC / U.S. Treasury style (added Dec 2026)

`risk_reporting/regulatory.py` plus `run_regulatory_report.py` turn the
same synthetic positions, limits and stress results into a filing pack
of the kind a wholesale-banking finance team produces for U.S.
regulators:

- **Schedules** — 28 reporting lines: Schedule A exposures by desk,
  Schedule B limit utilisation by desk and risk type, Schedule C
  liquidity coverage by scenario. Every line is built from source data;
  invalid rows (negative exposures, desks with no limit) are
  quarantined and never reach a schedule.
- **Prior-period variance analysis** — each of the 20 desk/risk-type
  lines is compared with the prior period (same trades, small seeded
  movement, without this period's new large trades). Lines moving past
  10% or $1m are flagged REVIEW with a plain-language driver. In the
  seeded run exactly 2 lines flag: Rates/VaR (+1294.5%) and
  FX/Concentration (+1712.0%), both also limit breaches — the new large
  trades behind them are named as the driver.
- **Data lineage** — every schedule field maps to its source table and
  column, transformation and owner, so any number traces back.
- **Process map** — the 8 production steps in order (ingest, validate,
  aggregate, reconcile, variance review, exception review, sign-off,
  file/distribute), each with an owner and the control that gates it.
- **Reconciliation** — Python aggregates must match the SQL aggregates
  exactly before the pack can proceed (zero-mismatch gate).

Run output adds `reports/regulatory_report.txt`,
`regulatory_schedules.csv`, `variance_analysis.csv`,
`data_lineage.csv` and `process_map.csv` (all open in Excel).

## What it validates

- **Completeness**: every position has a desk, risk type, and exposure.
- **Validity**: negative exposures are rejected into the exception
  queue, never aggregated.
- **Referential integrity**: every position's desk/risk type must have
  a defined limit; rows without one are queued as exceptions.
- **Limits**: utilisation vs limit for all 20 desk/risk-type groups.
- **Reconciliation**: Python aggregates must match the SQL `GROUP BY`
  aggregates exactly (within 0.01); any mismatch fails the run.
- **Stress**: coverage ratio vs the 1.00 threshold in each scenario.

The fixture plants 2 limit breaches on purpose (Rates/VaR and
FX/Concentration) and 2 bad source rows (a negative exposure and a
desk with no limit). The toolkit must flag both breaches and queue
both bad rows.

## Results of a run

```
Positions processed: 126
Limits checked:      20 (5 desks x 4 risk types)
Breaches:            2 — Rates/VaR 130.0% (exposure $19,496,374.10 vs
                       limit $15,000,000.00), FX/Concentration 160.2%
                       (exposure $12,819,153.78 vs limit $8,000,000.00)
Warnings:            0
Exceptions queued:   5 (2 limit breaches, 1 stress breach, 2 bad rows)
Reconciliation:      PASS — Python and SQL aggregates match on all 20 groups

Liquidity stress (coverage ratio = liquid assets / stressed outflows):
  Baseline  78.00 / 55.00 = 1.42  PASS
  Adverse   74.10 / 70.00 = 1.06  PASS
  Severe    68.64 / 85.00 = 0.81  BREACH
```

## How to run

```bash
pip install -r requirements.txt   # pytest only; everything else is stdlib
python run_report.py
python run_crr_review.py
python run_regulatory_report.py   # FRB / FFIEC / Treasury-style filing pack
python -m pytest -q
```

## Results of a run (with the AI monitor)

```
AI monitor: 2 utilisation anomal(ies) detected, 5 exception(s) triaged, breach rate 10.0%
```

The 2 anomalies are the planted Rates/VaR spike (2026-11-24, z = +43.43)
and the FX/DV01 drop (2026-11-18, z = −25.00). The 5 triaged exceptions
rank the FX/Concentration breach (160.2% utilisation) first at
priority 4, then the Rates/VaR breach and the Severe liquidity-stress
breach, then the two bad source rows as DATA_QUALITY.

`run_report.py` writes the SQLite database to
`risk_reporting.db`, the text report and CSVs to `reports/`, and
prints the summary above.

## Layout

```
risk_reporting/
  data.py        synthetic positions, limits, planted breaches/bad rows
  limits.py      utilisation, breach bands, validation, aggregation
  stress.py      liquidity-stress scenarios and coverage ratios
  pipeline.py    SQLite load, SQL GROUP BY aggregates, reconciliation
  report.py      text report + CSV outputs
  workflow.py    exception queue, sign-off checklist, scheduled-run summary
  ai_monitor.py  utilisation anomaly detection, exception triage
  crr_review.py  CRR loan-portfolio monitoring, lineage, KRIs, AI drafts
  regulatory.py  FRB / FFIEC / Treasury-style schedules, variance, lineage
  fpa.py         FP&A forecasting, expense plans, variance, business cases
run_report.py    runner
run_crr_review.py    CRR reporting runner
run_regulatory_report.py   regulatory filing-pack runner
tests/           72 pytest tests (49 existing + 16 CRR + 7 regulatory)
```

## Honest limits

- The data is synthetic and small (126 positions); nothing here proves
  performance or correctness on a real book.
- The stress test is a simple coverage-ratio calculation, not a
  regulatory liquidity model (no LCR/NSFR calculation, no maturity
  ladder, no behavioural assumptions).
- The "scheduled run" is a function that prints a summary line, not a
  real scheduler; the sign-off checklist is a CSV, not a workflow
  system with approvals or audit trails.
- Built with Python, SQL (sqlite3), pytest, and data validation only.
- The CRR portfolio, KRI thresholds and quarterly trends are synthetic
  and illustrative; they are not regulatory calculations or real book data.
  It does not use Alteryx, UiPath, or Tableau, and it claims no
  people-leadership experience.

## Counterparty credit-risk exposure (added Dec 2026)

`risk_reporting/counterparty.py` maps synthetic transactions from multiple
front-office-style source systems to credit groups, counterparties, products
and sectors; aggregates net exposure (MTM less margin posted, floored at
zero) by each dimension; runs data-validation checks (duplicate trade IDs,
unknown counterparties, missing credit groups, non-positive notionals) with
planted defects; assigns internal risk ratings (1-Strong to 6-Substandard)
from leverage, liquidity and external rating; and renders a daily exposure
report plus Excel-ready CSV via `run_counterparty_report.py`.

```bash
python run_counterparty_report.py   # writes reports/counterparty_exposure.txt/.csv
python -m pytest tests/test_counterparty.py -q
```
