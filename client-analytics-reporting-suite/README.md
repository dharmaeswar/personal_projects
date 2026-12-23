# Client Analytics Reporting Suite

A portfolio project for a Client Quantitative Analyst role (Bank of America
style). It turns synthetic client, transactional, operational and
performance data into the reporting a Client Quantitative Analyst delivers
every day: KPI dashboards, trend analysis, and a stakeholder summary —
with the data validation, quality assurance and reconciliation that keeps
the numbers trustworthy.

**All data is synthetic and seeded.** No real clients, accounts,
transactions or bank data are used, and nothing here claims any
affiliation with Bank of America or any real company.

## What it does

- **Extract & integrate** — 60 clients, ~90 accounts, 601 transactions
  (May–Oct 2026) and 120 operations events across 4 channels and 3 client
  segments, generated with a fixed seed and loaded into SQLite.
- **Validate & QA** — every transaction is checked for negative or missing
  amounts, duplicate transaction ids, and orphan accounts (accounts whose
  client does not exist). Bad rows go to an exception queue for review;
  they are never silently dropped or included in the KPIs.
- **Reconcile** — monthly-by-channel totals are computed independently in
  Python and in SQL (`GROUP BY`); the run fails if the two disagree by
  more than 0.01.
- **Analyze** — monthly KPIs (transaction count, volume, average ticket,
  active accounts), month-over-month volume change, KPIs by channel,
  top 10 clients by volume, and operations-event resolution times.
- **Report** — dashboard CSVs that open directly in Excel
  (`kpi_by_month.csv`, `kpi_by_channel.csv`, `top_clients.csv`,
  `ops_summary.csv`, `exceptions.csv`), a plain HTML dashboard
  (`dashboards/dashboard.html`), and a short stakeholder summary
  (`dashboards/summary.txt`).
- **Model** (`client_analytics/bi_measures.py`, added Dec 6, 2026 for a
  Business Intelligence Developer role) — exports a star schema
  (`dashboards/star_schema/`: `fact_transactions.csv` plus
  `dim_client`, `dim_account`, `dim_channel`, `dim_month`) and a
  measures catalogue (`measures_by_month.csv`,
  `measures_by_channel.csv`, `measures_catalogue.csv`) with five
  DAX-style measures: Total Volume, MoM % Change, Running Total,
  Channel Share %, Avg Ticket. The catalogue records each measure's
  DAX-style definition; values are computed in Python from valid rows
  only and cross-checked against SQL aggregates — the run fails on any
  mismatch. This module produces model-ready CSVs and measure
  definitions; it does not open or drive Power BI or any BI product.

- **Dashboard QA** (`client_analytics/dashboard_qa.py`, added Dec 8, 2026
  for a Business Analytics Advisor role) — the design, test and tuning
  step after a dashboard is built: a written dashboard spec
  (`dashboards/dashboard_spec.csv`) naming each KPI's definition, grain,
  audience, refresh cadence and filters; automated consistency checks
  that monthly and channel KPI totals reconcile, average tickets and
  month-over-month changes recompute, and no negative volumes reach the
  dashboard — the run fails on any mismatch; and timing of the two core
  KPI SQL queries against a 2-second budget, reported in
  `dashboards/dashboard_qa_report.txt` as a performance finding. This
  module tests the CSV/HTML dashboard this suite produces and the SQL
  behind it; it does not open or drive Tableau or any other BI product.

## What it validates

- **Completeness**: every transaction has an amount, account and month.
- **Validity**: negative and missing amounts are rejected to the queue.
- **Uniqueness**: duplicate transaction ids are caught (first copy kept).
- **Referential integrity**: accounts must belong to a known client.
- **Reconciliation**: Python aggregates must match SQL aggregates exactly.
- **Trends**: month-over-month volume change is computed from valid rows only.

The fixture plants 3 bad transactions on purpose (one negative amount,
one missing amount, one duplicate id) plus one orphan account. The
pipeline must flag all of them and exclude them from every KPI.

## Business-question briefs (`client_analytics/brief.py`)

Added Dec 7, 2026 for the Verizon **Business Intelligence Consultant**
role (Req R-1103315): a BI consultant's core job is translating a business
question into just the right analysis and sharing the answer as a written
report. Three seeded questions are answered from the same valid-only data
and written as Markdown reports in `dashboards/briefs/`:

- **Which channel is growing fastest?** — per-channel volume, first half of
  the period vs second half. On the seeded data: Phone +34.91%, Branch
  +23.66%, Online -13.12%, Mobile -29.15%.
- **Which client segment drives volume?** — per-segment share of valid
  volume. On the seeded data: Wealth $947,765.56 (37.03%, 215 txns),
  Small Business 32.10%, Retail 30.86%.
- **Where are operations delays longest?** — event types by mean resolution
  days. On the seeded data: Dispute 8.04 days (24 events), slowest of the
  four types.

Each brief states the answer in one line, lists the supporting numbers, and
carries the caveat that invalid rows are excluded from every figure. Empty
inputs produce an explicit "Insufficient data" answer instead of a crash.

## Service spares-supply-chain KPIs (`client_analytics/service_kpis.py`)

Added Dec 7, 2026 for the KLA **Business Intelligence Analyst** role
(Workday req 2642916-1, Ann Arbor MI): the executive reporting a services
BI team delivers from spares-supply-chain data — fill rate, backorder rate,
on-time delivery and lead time, by part category and by month, with the
trend, the risks and the opportunities stated in plain language. Over 240
seeded synthetic spares orders (May–Oct 2026) across 6 part categories:
237 valid, 3 quarantined (one over-fulfilled, one missing lead time, one
bad quantity) and excluded from every figure. On the seeded data: fill rate
95.40%, on-time delivery 48.52%, backorder rate 15.61%, average lead time
8.30 days; fill rate improved 2.31 points from the first half (94.26%) to
the second half (96.57%); Robotics strongest at 99.44% fill, Optics
weakest at 92.07% fill with a 20.00% backorder rate. Exports are an
Excel-ready CSV (`dashboards/service_kpis.csv`) plus a plain-language
executive summary (`dashboards/service_executive_summary.txt`). All part
ids, orders and figures are invented; nothing here uses real KLA data or
claims any affiliation with KLA or any real company.

## Medicaid line-of-business reporting (`client_analytics/medicaid_reporting.py`)

Added Dec 9, 2026 for the CVS Health **Sr. Data & Reporting Analyst
(SQL/SSRS)** role (Workday req R1106574, remote Louisiana): the reporting
a Medicaid managed-care team delivers — a monthly regulatory report
(enrollment, claims and paid amounts by category), an operational report
(claims turnaround and unpaid aging by bucket), a parameterized ad-hoc SQL
query library for day-to-day business questions, and SSRS-style report
definitions (dataset SQL, parameters, grouping, schedule) for the reports
the team maintains. Over 120 seeded synthetic members in 5 Louisiana
parishes and 300 synthetic claims (May–Oct 2026) across 5 categories:
298 valid claims, $479,911.08 paid; Physician is the largest paid
category at $121,464.82 (25.3%); Inpatient is slowest to pay at 26.2 days
on average (max 45 days); 4 unpaid claims sit in the aging buckets, one
per bucket. The fixture plants 4 bad rows on purpose (negative paid
amount, missing service month, a duplicate claim id, enrollment ending
before it starts); all 4 are quarantined and excluded from every figure,
and the regulatory report is reconciled Python vs SQL with 0 mismatches.
Exports are Excel-ready CSVs (`medicaid_regulatory_report.csv`,
`medicaid_operational_report.csv`, `medicaid_report_definitions.csv`)
plus a stakeholder summary (`medicaid_stakeholder_summary.txt`). All
members, claims and figures are invented; nothing here uses real Medicaid,
Aetna, CVS or Louisiana state data or claims any affiliation with any
real plan, state agency or company.

## Emerging biopharma commercial analytics (`client_analytics/biopharma.py`)

Added Dec 7, 2026 for the IQVIA **Analyst, Emerging BioPharma Analytics**
role (Req R1572215): the commercial analytics a biopharma consulting team
delivers from syndicated-style sales data — market share by product and
therapy area, period-over-period growth, and prescriber (HCP) targeting
by decile — over 6 synthetic products (3 oncology, 3 specialty), 120 HCPs
and 1,444 monthly sales rows (May–Oct 2026), with the same validation,
quarantine and Python/SQL reconciliation as the rest of the suite. The
fixture plants 4 bad rows on purpose (negative sales, missing sales, a
duplicate sale id, a sale for an unknown product); all 4 are quarantined
and excluded from every figure. On the seeded data: $182,039,400.00 valid
sales; ONC-C (myeloma) leads oncology at 40.12% of the therapy area;
SPC-C (neurology) grows +19.08% second half vs first half; decile 9–10
prescribers (24 HCPs) drive 19.32% of valid sales. Exports are Excel-ready
CSVs (`biopharma_market_share.csv`, `biopharma_growth.csv`,
`biopharma_prescriber_targets.csv`, `biopharma_exceptions.csv`) plus a
stakeholder summary (`biopharma_summary.txt`). All product names, HCP ids
and sales figures are invented; nothing here uses real IQVIA syndicated
data or real drug names. Run it standalone with `python run_biopharma.py`.

## Run it

```bash
python run_dashboard.py
python run_biopharma.py
python -m pytest -q
```

## Results of a run

```
Transactions processed: 601 (593 valid, 9 exceptions queued for review).
Total valid volume: $2,559,161.42 across 593 transactions.
Dashboard files written to dashboards: dashboard.html, exceptions.csv,
kpi_by_channel.csv, kpi_by_month.csv, ops_summary.csv, summary.txt,
top_clients.csv
Star schema files: dim_account.csv, dim_channel.csv, dim_client.csv,
dim_month.csv, fact_transactions.csv; measure files:
measures_by_channel.csv, measures_by_month.csv, measures_catalogue.csv
Total valid volume: $2,559,161.42; measure check vs SQL: 0 mismatches.
```

Biopharma run (`python run_biopharma.py`):

```
Sales rows processed: 1444 (1440 valid, 4 exceptions queued for review).
Total valid sales: $182,039,400.00 across 6 products and 2 therapy areas.
Market share by product (% of its therapy area):
  PRD-03 ONC-C (myeloma) leads oncology at 40.12%; SPC-C (neurology) leads
  specialty at 38.57% and grows +19.08% second half vs first half.
Decile 9–10 prescribers (24 HCPs) drive 19.32% of valid sales.
Data quality: 4 exceptions queued; Python/SQL reconciliation mismatches: 0.
```

Medicaid run (part of `python run_dashboard.py`):

```
Medicaid LOB reporting: 298 valid claims, 120 valid members,
4 exceptions; $479,911.08 paid; files: medicaid_regulatory_report.csv,
medicaid_operational_report.csv, medicaid_report_definitions.csv,
medicaid_stakeholder_summary.txt.
```

Tests: 70 passed (`python -m pytest -q` → `70 passed in 1.40s`).

## BI delivery pack (`client_analytics/bi_delivery.py`)

Added Dec 10, 2026 for a Data Analyst III role (SQL / Power BI /
Databricks / Excel-VBA). Generates the three hand-off artifacts a data
analyst maintains from the one measures catalogue, so they cannot drift:
Databricks SQL gold views (`vw_kpi_by_month`, `vw_kpi_by_channel`, plus a
reconciliation query), a Power BI DAX measures file, and an Excel VBA
refresh macro (refresh query tables, stamp refresh time, warn if stale).
Totals are reconciled (months = channels = catalogue total) before
anything is written; a mismatch writes nothing. These are generated text
artifacts — nothing connects to Databricks, Power BI, or Excel.

```bash
python -m pytest tests/test_bi_delivery.py -q
```

## Wealth Management quant analytics (`client_analytics/wealth_analytics.py`)

Added Dec 11, 2026 for a Quant Analytics Associate - Wealth Management
role (segmentation, financial products and money movements; statistical
methods and causal inference; AI / agentic AI use cases; SQL + Python).
Over 240 seeded synthetic wealth clients and 4,800 monthly money-movement
rows (Sep-Dec 2026) across managed, mutual fund, ETF, banking and lending
products: rule-based segmentation (Emerging Affluent / Affluent / High Net
Worth / Ultra High Net Worth) with asset shares; net flows by product
cross-checked in SQLite SQL against the Python totals (0 mismatches);
Welch t-test and Cohen's d for treated vs control net flow;
difference-in-differences estimate of a synthetic advisor-outreach pilot
(+$6,201 per client-month; parallel trends assumed, not tested, on
invented data); variance inflation factors (all ~1.01 on the seeded book,
inf under planted perfect collinearity); ridge regression for net-flow
drivers; cosine look-alike scores to the High Net Worth centroid; and a
value/(effort+risk) ranking of AI use cases (money-movement anomaly
alerts first). All data is synthetic; nothing uses real client, advisor
or balance data or claims any affiliation with JPMorganChase.

```bash
python -m client_analytics.wealth_analytics
python -m pytest tests/test_wealth_analytics.py -q  # 12 tests; full suite 71 passed
```

## Peer benchmarking module (added Dec 11, 2026)

`client_analytics/peer_benchmarking.py`, added for a Visa Consulting &
Analytics Benchmarking Analyst role: 24 seeded synthetic peer institutions
across consumer credit, debit, credit union, small business and commercial
card segments, each with revenue per account, portfolio profitability,
growth, engagement, credit loss and operating-expense ratio. Incoming peer
rows are validated for completeness and consistency (bad rows queued as
exceptions, never dropped silently); a client is benchmarked per metric
against the peer median and top-quartile threshold with percentile rank and
signed gap-to-median / gap-to-top-quartile (lower-is-better handled for
credit loss and opex); a profitability gap is decomposed into revenue,
credit and opex drivers plus residual, summing exactly to the total; and
findings are emitted as executive-ready plain-language summary lines,
largest opportunities first. All data is synthetic; no real institution,
client or Visa data is used.

```bash
python -m pytest tests/test_peer_benchmarking.py -q  # 6 tests; full suite 77 passed
```

## Payments consulting module (added Dec 12, 2026)

`client_analytics/payments_consulting.py`, added for a Visa Consulting and
Analytics Analyst role (REF091334W): detailed client-data analysis for a
payments consulting team over 18 seeded synthetic segment-months
(consumer credit, debit, small business; Jan-Jun 2026). Incoming rows are
validated for completeness and consistency (bad rows queued as exceptions,
never dropped silently); each segment is summarised by volume share,
second-half vs first-half growth, spend per account, transactions per
account, average ticket and digital share (debit drives 46.6% of volume;
small business grows fastest at 6.6%); a segment's volume change is
disaggregated into active-accounts, frequency and ticket drivers whose log
contributions sum exactly to the total; and findings are emitted as a
ranked plain-language storyline plus a client-ready presentation outline
(executive summary, growth themes, segment deep dive, recommendations),
each slide carrying one key message and its supporting metric. All data is
synthetic; no real client, issuer or Visa data is used.

```bash
python -m pytest tests/test_payments_consulting.py -q  # 8 tests; full suite 85 passed
```

## Strategy & analytics module (added Dec 12, 2026)

`client_analytics/strategy_analytics.py`, added for a Cigna Group
Strategy & Analytics Advisor, C&CE - Evernorth role (req 26015004):
customer-experience / service-operations strategy analytics over 48
seeded synthetic segment-months (digital self-service, phone support,
provider services, pharmacy support; 12 months). Incoming rows are
validated (bad rows queued as exceptions, never dropped silently);
each segment is summarised by interaction share, H2-vs-H1 growth,
first-contact resolution, satisfaction and total service cost
(digital grows fastest, +20.3% H2 vs H1, at 47.2% of interactions;
phone support has the lowest first-contact rate, 68.9%, and the
largest cost); a segment's cost change is disaggregated into volume
and unit-cost log drivers summing exactly to the total; a
digital-shift business case reports NPV and payback under
downside/base/upside savings scenarios (base NPV $2,193,804, payback
1.4 years on the seeded inputs); Python totals are reconciled in
SQLite SQL (max gap $0.00); and findings are emitted as a ranked
plain-language storyline. All data is synthetic; no real member,
client, health-plan or Cigna/Evernorth data is used.

```bash
python -m client_analytics.strategy_analytics
python -m pytest tests/test_strategy_analytics.py -q  # 10 tests; full suite 95 passed
```

## Update Dec 12, 2026 — City National Bank of Florida Financial Analyst (2026-6547)
Added `client_analytics/fpa.py`: synthetic monthly bank financials by line of
business, budget-vs-actual variance report with adverse follow-up flags,
line profitability/margin/revenue-concentration, least-squares profit
forecast for budgeting support, efficiency/net-margin ratios, and
Excel-ready CSV export. 8 new tests in `tests/test_fpa.py` (103 suite total).
All data synthetic; no real bank figures.

## Client reporting module (added Dec 15, 2026)
`client_analytics/client_reporting.py`, added for a Franklin Templeton
Client Reporting Analyst role (869984): synthetic account-month
portfolio reporting — row validation with an exception queue (bad rows
never silently dropped), portfolio vs benchmark return and excess
return by account-month, asset-class contribution that reconciles to
the portfolio return, Excel-ready CSV rows, and plain-language
commentary lines for client reports/presentations. All data synthetic;
no real client, fund or Franklin Templeton data; does not use
Snowflake, FactSet or Aladdin.

```bash
python -m client_analytics.client_reporting
python -m pytest tests/test_client_reporting.py -q  # 7 tests; full suite 110 passed
```

## GMP / business-operations BI scenarios (added Dec 20, 2026)
`client_analytics/gmp_bi.py`, added for a Regeneron Business Intelligence
Analyst role (r53490, Troy NY): synthetic GMP batch operations (360 valid
batches, Jul-Dec 2026, 3 lines) with validation/quarantine of 4 planted
faults, dashboard-ready KPIs by line and month (right-first-time 72.5%,
deviation rate 27.5%, avg cycle 29.88 days, cost/unit $116.10), a diagnosis
naming the weakest line (LINE-B, 70.0% RFT vs LINE-C 76.67%), and explicit
downside/base/upside scenario models whose assumptions (demand, deviation,
cycle time, added cost) are stated in code with trade-offs and a plain
recommendation per scenario. Exports `dashboards/gmp_kpi_by_line.csv`,
`gmp_scenarios.csv`, `gmp_exceptions.csv`, `gmp_summary.txt` -- the data
product Power BI/Tableau would consume; this module does not drive either
tool. All data synthetic; no real Regeneron/GMP data and no pharma-domain
experience claimed.

```bash
python -m pytest tests/test_gmp_bi.py -q  # 6 tests; full suite 116 passed
```

## Update Dec 22, 2026 — single-family mortgage BI
Added `client_analytics/single_family_bi.py` for a Single Family Business
Intelligence role: synthetic loan KPIs (delinquency rate, origination
volume, avg UPB), data-quality validation with named defects, by-state
breakdowns, month-over-month trend and a stakeholder narrative, with plain
metric definitions. Synthetic data only; no Power BI/Tableau product or
real mortgage data claimed. 10 new tests; 126 tests pass.

## Update Dec 23, 2026 — reporting & portfolio analytics
Added `client_analytics/portfolio_reporting.py` for a Reporting and
Portfolio Data Analyst role: synthetic operational/financial/performance
metrics, recurring and ad hoc reporting slices, data validation/QA with
named defects, least-squares forecasting with forecast-accuracy (bias/MAPE)
monitoring and methodology refinement, capacity/workload planning and
financial projections, trend/risk/opportunity flags, and a concise
executive narrative with actionable recommendations. Dashboard-ready rows
are the data product Power BI/Tableau/Excel would consume; no such tool,
healthcare data, or portfolio domain experience is claimed. 10 new tests.
