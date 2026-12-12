# Credit Review Data Quality & BI

A portfolio project for the Capital One **Principal Associate, Data Analyst –
Credit Review** role (Req R1005985). It covers the three work types in that
job description — Innovation, Business Intelligence and Data Management —
over a synthetic credit-review portfolio.

**All data is synthetic and seeded.** No real bank, customer, or loan data is
used, and nothing here is a claim about any real institution.

## The problem

A Credit Review team needs to trust the data behind its findings. Reviews
arrive from a workflow system, loans from an origination system, and
findings pile up across business units. Before any dashboard is believed,
the data has to be checked (completeness, uniqueness, validity,
referential integrity), every metric has to trace back to its source
tables (lineage), every governed field needs a plain-language definition,
and access to sensitive data has to be controlled. This project does all
four, then builds the BI dashboard on top of the checked data.

## What it does

- **Data quality monitoring** (`credit_review_bi/quality.py`) — 9 checks
  over loans, reviews and findings: completeness of risk rating and
  outstanding balance, loan-id uniqueness, non-negative balances,
  ratings in 1–6, cycle days in 1–90, findings pointing at real reviews,
  reviews pointing at real loans, severity in the allowed set. Each
  failing check names the exact rows that failed. A data-quality score
  (share of checks passing) feeds the dashboard.
- **Metadata, lineage and business definitions** — every dashboard metric
  maps to its source tables, and every governed field has a
  plain-language business definition.
- **Data-access governance** (`credit_review_bi/governance.py`) — a
  metadata catalog (owner, source system, sensitivity, retention) and a
  role-based governor: analysts read Internal data, auditors read
  Restricted data only for an audit purpose, admins have full access.
  Every decision is logged.
- **BI dashboard** (`credit_review_bi/metrics.py`) — portfolio by segment
  and risk rating, reviews by outcome and type, median review cycle
  time, overdue reviews, open/overdue findings by severity and category,
  plus the data-quality score. `run_bi.py` writes `dashboard_report.txt`
  and `dashboard_metrics.csv`.

A few bad rows are planted on purpose (a duplicated loan id, a negative
balance with a missing rating, an orphan finding) so the checks have real
defects to catch — the dashboard honestly reports the failures instead of
hiding them.

## How to run

```bash
python -m pytest -q          # test suite
python run_bi.py              # writes dashboard_report.txt + dashboard_metrics.csv
```

`run_bi.py` exits non-zero while any quality check fails, so it can sit
behind a scheduled job or CI gate. Standard library only; pytest is the
only test dependency.

## Files

- `credit_review_bi/data.py` — seeded synthetic loans, reviews, findings
- `credit_review_bi/quality.py` — quality checks, score, lineage, definitions
- `credit_review_bi/governance.py` — metadata catalog, access governor
- `credit_review_bi/metrics.py` — dashboard metrics and text report
- `run_bi.py` — entry script (report + CSV)
- `tests/` — pytest suite (data, quality, metrics, governance)

## Power BI semantic-model export (added Dec 10, 2026, Ally Sr Analyst BI R2601289)

`credit_review_bi/powerbi.py` turns the checked data into what a Power BI
front-end team consumes: a star schema (`fact_loan_review` plus segment,
risk-rating and severity dimensions), a five-measure DAX catalogue (Total
Outstanding, Loan Count, Open Findings, Median Cycle Days, Data Quality
Score) with plain-language definitions, warehouse SQL view definitions for
the same model, and a refresh gate that quarantines defective rows
(duplicate loan id, negative balance, missing rating, orphan finding) with
named reasons instead of letting them reach a dashboard. CSV export is
built in for self-service use. Synthetic data only; nothing drives a real
Power BI service or warehouse. Tests: `tests/test_powerbi.py` (26 total).

## Private-credit BI layer (added Dec 10, 2026, BlackRock PFS R265901)

`credit_review_bi/private_credit.py` extends the project for a Business
Intelligence Developer / Business Analyst role supporting public & private
loan, CLO and long/short credit desks (BlackRock Private Financing
Solutions, req R265901). It builds a seeded synthetic loan book (120 clean
loans, $4,401.97M funded, $1,309.10M unfunded, 529.5 bps funded-weighted
average spread), quarantines 3 planted defects (duplicate loan id,
negative funded amount, funded exceeding commitment) with named reasons,
and computes desk metrics in Python — exposure by sector/strategy/rating,
maturity wall, top-borrower share (5.75%) and borrower HHI (0.0282). The
MS-SQL (T-SQL) a BI developer would ship is catalogued in `MSSQL_QUERIES`
(sector/strategy exposure, maturity wall with cumulative window, TOP 10
borrowers, stale-NAV check; every query excludes quarantined rows), and
`reconcile_sql` runs the portable equivalent in SQLite and fails if SQL
and Python disagree. `dashboard_specs` defines matching Power BI pages
and Tableau worksheets over the same governed measures. Synthetic data
only; nothing drives a real SQL Server, Power BI or Tableau service.
Tests: `tests/test_private_credit.py` (35 total, all passing).

## Business-development analytics layer (added Dec 12, 2026, Millennium REQ-32241)

`credit_review_bi/bd_analytics.py` extends the project for a Data Analyst,
Business Development role (Millennium, req REQ-32241, New York). Over a
seeded synthetic BD pipeline (124 rows from CRM/ATS/referral/market-data
sources; 4 planted defects — duplicate id, negative AUM, invalid stage,
missing owner — quarantined with named reasons, leaving 120 valid rows),
it profiles data fitness by source (90.32%–100%), maintains a 5-metric
definition registry (business definition, source system, owner, refresh,
acceptance criteria), computes an OKR/KPI scorecard against targets
(partnered teams 9 vs 15, conversion 8.41% vs 15%, analyst pipeline 722
vs 600, data fitness 96.77% vs 99%), reconciles SQL (joins, window
functions) against Python totals with zero mismatches, and validates
3 user stories with acceptance criteria and UAT status (2 passed,
1 pending). `run_bd_analytics.py` writes `bd_scorecard.txt`/`.csv` and
exits non-zero on reconciliation or story-validation failure. Synthetic
data only; no real firm, portfolio-manager or candidate data, and no
affiliation with Millennium is claimed. Tests: `tests/test_bd_analytics.py`
(44 total, all passing).
