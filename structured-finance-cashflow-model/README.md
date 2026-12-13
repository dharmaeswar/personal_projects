# Structured-Finance Cash Flow Model

A tranched ABS/RMBS cash-flow waterfall engine in Python — the kind of model
an Analytics & Modeling Analyst builds to develop, review, and maintain
structured-finance cash-flow models: a synthetic collateral pool, a priority
of payments across senior / mezzanine / subordinate tranches, OC and IC
performance tests, trigger diversion to sequential pay, scenario and
sensitivity analysis, macro stress testing, and an Excel cash-flow workbook
for reviewer sign-off.

Built as the role project for Moody's — Analytics & Modeling Analyst, Ref
15471 (structured-finance cash-flow modelling, RMBS and consumer/commercial
ABS, priority of payments, triggers, performance tests, scenario and
sensitivity analysis, macro stress testing).

**All data is synthetic and seeded in code.** No real deal, borrower,
collateral, or Moody's data appears anywhere, and nothing here was used in
production or by any real company.

## What it does

- **Collateral pool** (`sf_cashflow/pool.py`) — a $100mm amortising loan pool
  (WAC 6.5%, 360 months): scheduled interest and principal, PSA-driven
  prepayments, CDR-driven defaults with a recovery rate, servicing fee.
  Collections, losses, and recoveries reconcile exactly every month.
- **Waterfall** (`sf_cashflow/waterfall.py`) — priority of payments: servicing
  fee, senior interest, mezzanine interest, subordinate interest, principal,
  reserve top-up, residual to equity. Capital structure 70 / 20 / 10
  (A 4.5%, B 6.5%, C 9.0%).
- **Performance tests, every month** — OC test (pool balance / senior
  balance >= 1.15), IC test (interest collections / senior interest >= 1.20),
  cumulative-loss trigger (cumulative defaults / original balance <= 10%).
  While all tests pass, principal is paid pro-rata; once any test fails,
  principal switches to sequential pay (senior first) until tests pass again.
- **Scenarios** (`sf_cashflow/scenarios.py`) — base, rates up/down 200bp
  (prepayment speeds), fast/slow prepayment (PSA 300 / 50), default stress
  (CDR 5%), macro stress (CDR 8%, slow prepayments, 25% recovery).
- **Sensitivity** — one-factor bumps off the base case: CDR +100bp / +300bp,
  PSA 200 / 50, recovery 25% / 60%, showing the effect on cumulative loss
  and on the first-loss C tranche.
- **Reporting** (`sf_cashflow/report.py`) — plain-text and JSON summaries
  plus an Excel workbook (`output/structured_finance_cashflows.xlsx`) with
  three sheets: a monthly cash-flow schedule, a scenario summary, and a
  trigger-test sheet — the spreadsheet-based view a reviewer signs off.

## Verified results (`python run_demo.py`)

Base case ($100mm pool, PSA 100, CDR 2%, 40% recovery, 153 months):

| Tranche | Cash | Interest | Principal | Ending balance | WAL |
|---|---|---|---|---|---|
| A (senior) | $91,077,942 | $21,077,942 | $70,000,000 | $0 | 6.69 yrs |
| B (mezzanine) | $26,429,220 | $11,198,332 | $15,230,889 | $4,769,111 | 7.32 yrs |
| C (subordinate) | $12,257,070 | $7,886,796 | $4,370,274 | $5,629,726 | 3.63 yrs |

Cumulative loss $7,864,854; residual to equity $2,409,397; fees $1,641,539.
First trigger breach in month 78 (cumulative defaults cross 10%).

Scenario highlights: macro stress drives cumulative loss to $30,015,637 and
C-tranche cash down to $9,372,427, with the trigger breaching in month 16;
default stress (CDR 5%) gives loss $16,081,357, C cash $9,920,517, breach in
month 26. Sensitivity: CDR +100bp lifts cumulative loss to $10,971,120 and
cuts C cash to $11,146,316 (breach month 46); CDR +300bp lifts loss to
$16,081,357 and cuts C cash to $9,920,517.

**Tests:** 22 passed, 0 failed (`python -m pytest tests/ -q`) — pool
amortisation and PSA/CDR behaviour, waterfall priority and cash
reconciliation (collections = fees + tranche cash + residual + ending
reserve, to the dollar), trigger diversion to sequential pay, scenario and
sensitivity monotonicity, and the Excel workbook (3 sheets, schedule rows
match the run).

## How it differs from the other projects in this repo

- `term-structure-mbs-valuation` values agency MBS pass-throughs (one
  untranched pool, OAS, prepayment model) — it has no tranches, no priority
  of payments, no OC/IC tests, and no trigger diversion.
- `ccar-stress-loss-validation` validates a loan-loss forecasting model
  (outcomes analysis, calibration, CCAR scenarios) — it forecasts losses, it
  does not run cash through a deal waterfall.
- `fixed-income-portfolio-risk-scenarios` prices a bond portfolio and reports
  VaR and scenario P&L — portfolio risk, not structured-finance cash flows.
- `compliance-model-risk-validator` validates a transaction-monitoring model
  — a different model-risk problem entirely.

## Honest limits (stated in the README)

The pool is a single representative amortising pool, not loan-level data;
there is no loan-level delinquency roll, no legal-document parsing
(indentures, pooling and servicing agreements, offering memoranda), no
Moody's proprietary software, and no rating methodology. Interest shortfalls
are tracked, not capitalised. The model demonstrates structured-finance
cash-flow engineering for this role. It is NOT claimed as job experience on
the resume — building structured-finance cash-flow models as a job duty, and
interpreting legal deal documents, stay gaps (see the application package
notes).

## Run

```bash
pip install -r requirements.txt
python -m pytest tests/ -q   # 22 passed
python run_demo.py            # base case, scenarios, sensitivity, workbook
```

## ABS research analytics (`sf_cashflow/abs_research.py`, added Dec 13, 2026)

Added for Bank of America — Analyst/Associate, ABS Research Associate
(Job ID 26044974, Securitized Products Research). A synthetic remittance
snapshot across auto, credit card, consumer loan, student loan, equipment
and esoteric ABS with: annualized net loss (CDR x severity), excess spread,
30+/60+/90+ delinquency pipeline and late-stage share, credit-enhancement
coverage and breakeven CDR multiple, secondary-spread relative value
(spread bp per 1% net loss, cheap/fair/rich vs cross-sector median),
sector macro stress (CDR multipliers + severity add-ons, surveillance flag
below 1.5x stressed CE coverage), and a publication-style summary (spread
movers, relative-value ranking, stress flags, new issuance). Sample output:
esoteric widest mover (+14bp to 210bp), equipment cheapest on spread per
unit loss, macro-stress flags on credit card / consumer loan / student
loan, $17.1bn trailing-month synthetic issuance. Flags are research
screens, not rating actions. All data synthetic.

**Tests:** 34 passed, 0 failed (`python -m pytest tests/ -q`) — the 22
above plus 12 ABS-research tests.
