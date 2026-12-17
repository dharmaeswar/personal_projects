# Supply Chain Master Data Health Monitor

A portfolio project for the Pure Storage (Everpure) **Data Analyst, Master
Data Management, Supply Chain** role (Greenhouse 8444445, Santa Clara).
It does the job the JD describes — SQL querying and modeling plus BI
operational reporting — over seeded SAP-style master data: it monitors
data quality across the five core supply-chain domains (item, product,
bill of materials, sourcing, logistics), reports health KPIs, traces
anomalies to their root cause, and hands data stewards an exception
report they can work through.

**All data is synthetic and seeded.** No real company, item, supplier, or
plant data is used, and nothing here is a claim about any real institution.

## The problem

Trusted master data is the foundation of supply-chain operations. When an
item has no description, a BOM points at a component that does not exist,
a sourcing row names no supplier, or a lane references an unknown plant,
planning, sourcing, logistics, and order management all work from broken
inputs. This project measures that health every day and points at the
systemic cause behind the defects, instead of leaving stewards to find
them one spreadsheet at a time.

## What it does

- **SQL data-quality rules** (`master_data/quality.py`) — 18 rules, each
  one SQL query over the seeded tables: completeness (missing
  descriptions, units of measure, suppliers), uniqueness of reference
  (products, BOM lines, sourcing rows, and lanes must point at items
  that exist), validity (known plants, positive quantities, lead times,
  and transit days), lifecycle controls (DRAFT records that were never
  released), and freshness (SAP sync within 7 days). A rule passes when
  its query returns zero rows.
- **KPI reporting** (`master_data/kpi.py`) — overall health score (share
  of rules passing), per-domain health, lifecycle mix per domain, and SAP
  integration failure rates, all computed with SQL aggregations — the
  same numbers an operational BI dashboard would read.
- **Root-cause analysis** (`master_data/root_cause.py`) — every violation
  is classified into a systemic cause (missing reference, missing value,
  invalid value, stale sync, unreleased state) with the downstream
  impact spelled out, and SAP integration failures are grouped by
  failure reason.
- **Operational reporting** (`master_data/report.py`) — a plain-text
  health dashboard, a KPI CSV, and an exception report listing every
  violating record with a recommended fix, so stewards work the queue
  instead of re-querying.

## How to run

```bash
python -m pytest -q          # test suite (30 tests)
python run_health.py          # writes health_dashboard.txt, health_kpis.csv,
                              # exception_report.csv, root_cause_report.txt
```

`run_health.py` exits non-zero while any quality rule fails, so it can
sit behind a scheduled job or CI gate. Standard library only; pytest is
the only test dependency. The SQL runs on SQLite (`sqlite3`), which is
the local stand-in for the SAP/ERP store the real job queries — the
rules themselves are plain SQL and would run unchanged against any
relational master-data store.

## What the seeded data shows

The seed plants 17 defects on purpose, so the monitor has real anomalies
to catch: 1 of 18 rules passes (overall health 5.6%), 17 violations across
42 master-data rows. The biggest systemic cause is invalid values (5
violations: an unknown plant code, a zero BOM quantity, a negative lead
time, an unknown lane plant, zero transit days), followed by missing
values and missing references (4 each). The SAP integration log shows 19
failed records, led by a stale snapshot load (12 records).

## Project layout

```
master_data/
  seed.py        Seeded SAP-style tables: items, products, bom, sourcing,
                 logistics, integration_log
  quality.py     The 18 SQL data-quality rules and the runner
  kpi.py         Health, compliance, lifecycle, and integration KPIs
  root_cause.py  Cause classification and integration failure grouping
  report.py      Dashboard text, KPI CSV, exception report
run_health.py    CLI entry point
tests/
  test_master_data.py   30 tests: rules, KPIs, root cause, reports
```

## Update Dec 12, 2026 — costing master-data checks

Added `master_data/costing.py` for a Data Analyst II master-data/costing
role: synthetic product cost records are validated for duplicate SKUs,
missing/non-positive costs, negative margin (cost above list price),
stale costing (older than 180 days), and currency mismatch; exceptions
carry a recommended fix and group into a steward escalation queue, with
a spreadsheet-style average-margin summary over clean records.
7 new tests (`tests/test_costing.py`); 37 tests pass in total.

## Update Dec 17, 2026 — sourcing-core checks

Added `master_data/sourcing_core.py` for the Home Depot Software Engineer
II, Supply Chain Sourcing Core (Remote) role (Req201428): plain-SQL
sourcing-core queries over the seeded item/supplier tables — active items
with no usable supplier (8 of 12 active items; sourcing coverage 33.3% on
the defect-seeded data), single-source concentration risk, lead-time
outliers (missing, non-positive, or over 60 days), and a per-supplier
scorecard (active item count, average lead time) plus a one-dict health
summary for a dashboard/alert job. 8 new tests
(`tests/test_sourcing_core.py`); 45 tests pass in total.
