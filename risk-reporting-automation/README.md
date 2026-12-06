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
  fpa.py         FP&A forecasting, expense plans, variance, business cases
run_report.py    runner
tests/           49 pytest tests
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
  It does not use Alteryx, UiPath, or Tableau, and it claims no
  people-leadership experience.
