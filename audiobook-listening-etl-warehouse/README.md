# Audiobook Listening ETL Warehouse

A portfolio project for an **Amazon — Software Development Engineer, Data
(Audible)** role (Job 10611635, Newark, NJ). It builds the data product the
role asks for over synthetic audiobook listening events: raw events are
ingested and validated, sessionized, and loaded into a star-schema
warehouse, with data-quality checks and alerting, compliance workflows
(classification, retention, access control), and BI datasets a tool like
Amazon QuickSight would consume.

**All data is synthetic and seeded.** No real Audible, Amazon, listener, or
title data is used, and nothing here describes a real platform's traffic or
a production pipeline. Title and author names are invented.

## Runs locally, without a cluster or an AWS account

Redshift, Spark, and AWS are not installed here, so the warehouse runs
locally on SQLite and the pipeline runs on plain Python + the standard
library. Every operation names the warehouse operation it mirrors (sort /
dist keys, incremental load by watermark, SCD Type 2 history, columnar-style
star schema), so the same design maps one-to-one onto a real PySpark /
Redshift job. It does **not** pretend a cluster or cloud run happened.

## Problem statement

Listening events (play, pause, resume, seek, finish, error) arrive from
iOS, Android, web, Alexa, and car players. The raw stream is messy:
producers re-deliver events, some arrive late, a few rows are just wrong
(negative positions, unknown event types, bad prices). Downstream teams
need trusted listening tables — not the raw stream — with data-quality
SLAs, lineage, and governance they can audit, plus BI aggregates for
title performance, and compliance handling for member data.

## Pipeline

```
data/*.json  ──►  bronze: contracts validate, breaks quarantined
             ──►  silver: dedup + sessionize (30-min gap, finish closes)
             ──►  gold: star schema in SQLite
                        dim_date · dim_title (SCD Type 2) · dim_member
                        fact_listening_session · load_state (watermark)
             ──►  DQ checks + dq_alerts  ·  retention  ·  BI CSV exports
```

- **Contracts** (`listening_etl/contracts.py`) — every feed has a schema
  (required fields, types, allowed values, ranges). Breaks are quarantined
  with a reason, never silently loaded. Re-delivered `event_id`s are
  quarantined as duplicates, so a re-run never double-counts.
- **Sessionization** (`listening_etl/pipeline.py::sessionize`) — one
  session = one member listening to one title, split on a 30-minute gap or
  a `finish` event. Mirrors a Spark window-function sessionization.
- **Warehouse** (`build_warehouse`) — star schema with `dim_title` as
  SCD Type 2 (a price or duration change closes the old row and opens a
  new current row) and incremental loads by watermark (`load_state`), so
  re-running a load loads zero new rows.
- **Data quality** (`run_dq_checks`) — null checks, duplicate-session
  checks, sessions exceeding 150% of title duration, orphan member keys.
  Failures are written to `dq_alerts` for on-call alerting.
- **Compliance** (`apply_retention`, `can_access`, `classify_table`) —
  member data is `restricted`, listening behaviour `confidential`, catalog
  `internal`; role-based access control enforces it. Raw listening events
  are retained 365 days; older fact rows are archived.
- **BI** (`listening_etl/reporting.py`) — daily listening minutes per
  title, completion rate by genre, top titles by minutes; exported as CSV
  datasets for QuickSight ingestion.

## Run it

```bash
python3 run_pipeline.py            # end-to-end run on the sample data
python3 -m unittest discover -s tests -v   # 16 tests, stdlib only
```

Sample run: 25 valid events (3 quarantined), 6 titles, 5 members →
17 listening sessions; all DQ checks pass; top title "Signals in the
Dark" at 225.0 listening minutes across 2 listeners.

## Layout

```
listening_etl/
  contracts.py   source schemas + quarantine
  pipeline.py    ingest, sessionize, warehouse, DQ, retention, access
  reporting.py   BI aggregates + CSV export
  __init__.py
run_pipeline.py  CLI end-to-end run
data/            synthetic sample feeds (titles, members, listening events)
tests/           16 unittest tests
```

## How it maps to the role

| Job requirement | Where it lives here |
|---|---|
| ETL pipelines and data processing systems | `pipeline.py` bronze → silver → gold |
| Data models and transformations | star schema, SCD Type 2, `dim_title` / `fact_listening_session` |
| Clean, testable code | stdlib-only package, 16 tests, all passing |
| Data quality: checks and alerting | `run_dq_checks` + `dq_alerts` table |
| Compliance workflows (classification, retention, access controls) | `classify_table`, `apply_retention`, `can_access` |
| Large, complex data sets / Redshift-style warehouse | columnar-style star schema, sort/dist-key notes, incremental watermark loads |
| BI and visualization (QuickSight) | `reporting.py` CSV datasets |
| Unix/Linux | runs on Linux from the command line |
