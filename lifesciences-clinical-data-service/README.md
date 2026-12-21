# Life Sciences Clinical Data Service

A Python software service for clinical trial data, built as a portfolio
project for the IQVIA — Sr. Software Engineer (R1583832) application:
full-stack API work, AWS cloud infrastructure as Terraform code, a
GitLab CI/CD pipeline, test standards, query optimization, and code
review checks — all in a life-sciences domain.

**All data is synthetic and local.** Studies, subjects, visits and lab
results are invented and seeded deterministically (`random.Random(11)`).
Nothing here is real patient, trial, or IQVIA data, and no real AWS
resources are created: the Terraform config is declarative only and
has not been applied.

## The problem

A life-sciences software team needs one service that takes in lab
results from trial sites, refuses bad rows instead of loading them,
answers study/subject/visit questions over an API, and proves its
numbers two independent ways — while the whole thing ships through a
CI/CD pipeline onto cloud infrastructure defined as code.

## What it does

- **REST API** (`clinical_service/app.py`, stdlib `http.server`, no web
  framework) — `GET /health`, `/v1/studies`, `/v1/studies/{id}/subjects`,
  `/v1/subjects/{id}/visits`, `/v1/visits/{id}/labs`,
  `/v1/studies/{id}/lab-summary`, and `POST /v1/labs` for validated
  ingest. Bad posts get a 400 with the rule that caught them.
- **Seeded store** (`clinical_service/store.py`) — SQLite with foreign
  keys and indexes: 3 studies (oncology, cardiology, neurology),
  48 subjects, 240 visits, 720 lab results. Hot queries are checked
  with `EXPLAIN QUERY PLAN` to prove they use an index.
- **Data-quality rules** (`clinical_service/validation.py`) — six named
  rules (missing value, negative value, unknown lab code, missing
  subject, duplicate visit, out-of-range date). A failing row is
  quarantined with the rule that caught it and never reaches the tables.
- **Reconciliation** (`clinical_service/reports.py`) — every lab mean is
  computed twice, once in SQL and once in Python from the raw rows; the
  run fails on any mismatch. Per-study CSV exports plus a run summary.
- **Infrastructure as code** (`infra/`) — Terraform for AWS: S3 bucket
  for exported reports, RDS PostgreSQL for the clinical store, Lambda
  for the API, IAM role. Variables in `variables.tf`, outputs in
  `outputs.tf`. Not applied; no real resources exist.
- **CI/CD** (`.gitlab-ci.yml`) — test, lint, build, deploy stages:
  pytest, `compileall`, a Docker build, and a manual deploy job that
  runs `terraform init` + `terraform validate`.

## Results of a run

```
$ python run_service.py
seeded: {'studies': 3, 'subjects': 48, 'visits': 240, 'lab_results': 720}
planted bad rows quarantined: 6
reconciliation mismatches: 0
```

- 720 lab results loaded; 6 planted bad rows quarantined, one per rule.
- Reconciliation: 0 mismatches across all 3 studies and 3 lab codes.
- Lab means (per study, 80 results per code): ST-101 HGB 14.2000,
  ALT 30.8966, CREAT 0.9675; ST-102 HGB 13.9270, ALT 31.5712,
  CREAT 0.9574; ST-103 HGB 13.9349, ALT 32.6116, CREAT 0.9488.
- **42 pytest tests pass** (store, validation, API against a live
  server, reconciliation, infra config).

## Run it

```
python run_service.py                 # batch run: seed, quarantine, reconcile, export
python run_service.py --serve --port 8080   # then serve the API
python -m pytest -q                   # 37 tests
```

## Honest limits

- AWS only: the Terraform config targets AWS (S3, RDS, Lambda). Azure
  support is **not** built — no Azure resources, no Azure deployment
  config. The GitLab pipeline and Docker build have not been executed
  against a real runner; they are config files validated by tests, not
  a proven deployment.
- The service is single-process SQLite with a stdlib HTTP server; it is
  a portfolio demo, not a production system. No authentication,
  no real PHI handling, no production hardening.
- All study names, subject ids, dates and lab values are invented.

## Statistical-programming TLF layer (added Dec 13, 2026 — IQVIA MedTech fit)

`clinical_service/tlf.py` turns the seeded EDC-like lab rows into an
analysis dataset (720 rows; baseline at visit 1, change-from-baseline,
analysis flag), then produces Tables (36 study/parameter/visit cells,
n=16 each), Listings, figure-ready mean-change series, and define-like
variable metadata. Every table cell is independently recomputed in SQL
(double-programming style) — 0 mismatches. Variable names are
ADaM-inspired only; this is **not** CDISC SDTM/ADaM production work, no
SAS/R programs are included, and all data is synthetic. Tests: 42 pass
(37 before + 5 TLF).


## Device telemetry pipeline (added Dec 19, 2026 — J&J Biosense Webster fit)

`clinical_service/device_pipeline.py` converts synthetic device telemetry
into analysis-ready records: required-field, signal-range and duplicate
device/timestamp checks quarantine bad rows with named reasons; clean rows
carry a SHA-256 record hash; per-device count/mean summaries reconcile
input = clean + quarantined. All data is synthetic; this is not clinical
device production work and includes no R Shiny, Redshift, Snowflake or Glue.

## Study operations layer (added Dec 21, 2026 — AbbVie fit)

`clinical_service/study_operations.py` tracks synthetic study startup /
conduct / close-out milestones (per-phase done, late and on-time rates),
validates CDASH/SDTM-inspired interface specifications (domain/variable
naming, types, labels, duplicates — naming only, not CDISC production
work), and emits operational decision-support flags for open milestones
and phases below 80% on-time. All data synthetic; no GCP/SOP production
experience claimed. Tests: 50 pass (45 before + 5 study operations).
