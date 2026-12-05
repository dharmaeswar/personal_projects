# GenAI Insurance Analytics Pipeline

An automated analytics pipeline for a group-benefits (disability / life)
book — the kind of proof-of-concept a Data Scientist II builds in an
innovation hub: synthetic policy, claim and premium feeds are ingested
from files, integrated into a SQLite warehouse, modeled with complex
SQL, analyzed with regression and clustering, explained by a GenAI
layer, served through a REST API, and published as static-visualization
reports with artifacts in an S3-style store.

**All data is synthetic and seeded (seed 42).** No real policyholder,
employer, claim or premium data is used, and nothing here is a claim
about any real insurer or person.

## Runs locally, without AWS, an LLM, or a database server

No live cloud account, LLM, or database server is installed here, so
the project runs on the Python standard library plus pytest. Every
stand-in names the production equivalent it mirrors, and the code says
where the local stand-in ends:

| This project (local) | Production equivalent |
|---|---|
| `ingest.py` — CSV feeds -> SQLite staging tables | File I/O + database integration (DB2 / SQL Server / Teradata) |
| `store.py` — `ArtifactStore` addressed with `s3://` paths | boto3 S3 `put_object` / `get_object` / `list_objects_v2` |
| `analytics.py` — multi-table SQL, OLS regression, k-means | Complex SQL, statistical modeling, feature selection |
| `genai.py` — deterministic stand-in generator + groundedness check | Hosted LLM behind the same `generate()` interface |
| `api.py` — stdlib `http.server` REST API | FastAPI service exposing pipeline runs and summaries |
| `report.py` — text tables, ASCII charts, CSV/JSON reports | Static data visualization for leadership review |
| `pipeline.py` — ordered steps, run manifest, one retry | Automated analytics pipeline orchestration |

## What it does

- **File I/O ingest** (`ingest.py`) — reads `policies.csv`,
  `claims.csv`, `premiums.csv` from `data/` into SQLite staging
  tables with source + ingested-at stamps. Bad rows (bad dates,
  negative amounts, claims referencing unknown policies) are
  quarantined with a reason, never silently loaded.
- **Database integration** (`analytics.py`) — the claims mart joins
  claims to policies and premiums across three tables; loss ratio by
  product is computed in separate CTEs so the join never double-counts.
  Row counts and claim totals are reconciled between staging and mart.
- **Statistical modeling** (`analytics.py`) — OLS regression of claim
  duration on claim amount, correlation-based feature ranking
  (amount, lives covered, monthly premium), and k-means segmentation
  of claims by amount and duration.
- **GenAI explanations** (`genai.py`) — a deterministic stand-in
  generator writes a plain-language explanation of each claim outcome
  from its source facts. Every explanation is groundedness-checked
  before publication: each number it cites must appear in the source
  facts, and any number with no source match is flagged as a
  hallucination.
- **REST API** (`api.py`) — `GET /health`, `GET /runs`,
  `GET /claims/<id>/summary`, `POST /pipeline/run`.
- **Static visualization** (`report.py`) — loss-ratio tables, ASCII
  bar charts of claims paid by product, regression and segment
  summaries, plus CSV/JSON reports.
- **Automation** (`pipeline.py`) — seed -> ingest -> mart view ->
  analytics -> GenAI explanations -> report, with a run manifest
  (timings, row counts, retry record) stored as an artifact.

## How to run

```bash
pip install -r requirements.txt   # pytest only
python run_pipeline.py            # full pipeline + printed report
python -m pytest -q               # 18 tests
```

`run_pipeline.py` writes `output/warehouse.db`,
`output/analytics_report.{json,txt}` and artifacts under
`artifacts/genai-analytics-artifacts/` (reports + run manifest).

## Results of the run (real run, Dec 5, 2026)

```
Seeded: 60 policies, 180 claims, 720 premium rows
Ingested: 60 / 180 / 720, 0 quarantined
Claims analyzed: 180
Average claim duration: 88.37 days
Average claim amount: $12,619.77
Approval rate: 60.0%
Loss ratio: STD 0.6861, Life 0.6682, LTD 0.6193
Duration regression on amount: slope=-0.0003, intercept=92.54, R2=0.0022
Feature ranking (correlation with duration): premium_monthly -0.2035,
  amount -0.0474, lives_covered -0.0446
Claim segments (k-means, k=3): sizes [52, 63, 65]
GenAI explanations: 180/180 grounded
Reconciliation: row counts PASS, amounts PASS, all claims have a policy PASS
Tests: 18 passed, 0 failed
```

## Honest limits (stated in the code)

- Synthetic data only; the GenAI layer is a deterministic template
  stand-in, not a hosted LLM, and the S3 store, database and API are
  local stand-ins — no live AWS calls, no real model deployment, no
  production traffic, and no claim about any real company's systems.
- The regression is weak (R2 = 0.0022): claim amount barely predicts
  claim duration in this synthetic data, and the report says so
  instead of dressing it up. The pipeline demonstrates the modeling
  workflow; it is NOT claimed as job experience — production GenAI
  ownership and insurance-domain job experience stay gaps (see the
  application package NOTES.md).
