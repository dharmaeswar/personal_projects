# Insurance Analytics Engineering

A portfolio project for a **Senior Associate, Analytics Engineer** role
(New York Life style: dbt transformation pipelines across Databricks /
Postgres / BigQuery, layered modeling, data quality and governance,
semantic layer, CI/CD). It builds the analytics engineering surface for
a life-insurance business — policies, premiums, claims and agents — as
dbt-style layered SQL models with contracts, tests, PII governance,
lineage, a MetricFlow-style semantic layer, observability monitors and
PR-review gates, all runnable locally.

**All data is synthetic and seeded (seed 42).** No real policyholder,
agent, policy or claims data is used, and nothing here is a claim about
any real insurer.

## Runs locally, without dbt, Databricks, Postgres or BigQuery

dbt and the cloud warehouses are not installed here, so the project runs
locally on SQLite (Python standard library) plus pytest. The patterns
are the ones a dbt project uses, and the code says where the local stand-in
ends:

- **Layered models** (`models/`) — staging → intermediate → mart SQL,
  wired with `{{ ref() }}` and `{{ source() }}`, run in dependency order.
  `int_policy_monthly` is incremental: a watermark on `premium_month`
  means a re-run processes 0 new months.
- **Source contracts** (`models/schema.yml`) — per-source columns,
  freshness SLAs and PII tags; every source is validated before models run.
- **dbt-style tests** (`src/quality.py`) — unique, not_null,
  accepted_values, relationships, non_negative, range_0_1, plus two
  singular tests (premiums billed after a lapse, claims filed before
  issue). A failing test is a result, never an exception, and the rows it
  catches are quarantined: marts are built from clean rows only.
- **Governance** (`src/governance.py`) — column-level PII tagging
  (holder name, date of birth, SSN last-4); no PII column may appear in
  any mart. Lineage is derived from the `ref()` / `source()` calls in
  each model, and `CATALOG.md` regenerates from the models that ran.
- **Semantic layer** (`configs/semantic_layer.yaml`) — MetricFlow-style
  metric definitions (persistency rate, claims ratio, premium in force,
  policies in force, average claim amount). Each metric is validated
  against its mart and evaluated to one non-null value.
- **Observability** (`src/observability.py`) — freshness, volume-anomaly
  (z-score) and schema-drift monitors in the spirit of Monte Carlo.
  Monitors never raise on bad data; an alert is a result, not an error.
- **Self-healing** (`src/run.py`) — if the intermediate is behind the
  newest source month, the incremental load re-runs and the marts
  rebuild from it; the remediation is recorded in the report.
- **CI / PR review** (`src/ci.py`) — layer naming, test coverage,
  documentation, ref resolution, no `SELECT *`, metric validity and a
  regenerated catalog. The report reads like a PR review with a verdict.

## Marts

- `mart_persistency` — persistency by product and issue year (issued,
  in force, persistency rate, premium issued / in force).
- `mart_claims_experience` — claims experience by product (filed,
  approved, paid, premiums collected, claims ratio).
- `mart_agent_production` — agent production (policies sold, premium
  sold / in force, persistency rate).

## How to run

```bash
pip install -r requirements.txt   # pytest only
python run_pipeline.py            # seed -> contracts -> models -> tests -> reports
python -m pytest -q               # 27 tests
```

`run_pipeline.py` writes `output/warehouse.db`, `output/CATALOG.md`,
`output/MODELS.md`, `output/pr_review.txt` and
`output/insurance_analytics_report.{json,txt}`. The runner resets
`output/` first, so a re-run reproduces the numbers exactly.

## Results of the run (real run, Nov 29, 2026)

```
Sources: holders=60, agents=8, policies=122, premiums=1575, claims=43
Models: stg_policies 120, stg_premiums 1575, stg_claims 43,
  int_policy_monthly 1569 (watermark 0000-00),
  mart_persistency 9, mart_claims_experience 3, mart_agent_production 8
Data tests: 27 passed, 5 failed (all 5 are planted defects, see below)
PII: all 3 marts PASS (no PII columns)
Metrics: persistency_rate 0.7083, claims_ratio 0.5786,
  premium_in_force $644,175.38, policies_in_force 85,
  avg_claim_amount $16,388.43
Monitors: 11/11 PASS (freshness 5, volume 1, drift 5)
Self-healing: none needed — intermediate current at 2026-11
CI gates: 41/41 PASS — verdict APPROVE
```

The seed plants 13 bad rows on purpose (2 duplicate policies, 3 premiums
with a null policy, 2 negative premiums, 2 claims for an unknown policy,
1 claim filed before issue, 1 premium billed after lapse, 2 holders with
a missing date of birth). The 5 failing data tests catch exactly those:

- `stg_premiums.policy_id not_null`: 3 rows
- `stg_premiums.amount non_negative`: 2 rows
- `stg_claims.policy_id relationships`: 2 rows
- `premium_after_lapse` (singular): 1 row
- `claim_before_issue` (singular): 1 row

Contract checks catch the other two: `holders.dob` completeness (2 nulls)
and `premiums.policy_id` completeness (3 nulls). Staging dedupe keeps
120 distinct policies from 122 raw rows, and the intermediate excludes
all 6 bad premium rows (1575 → 1569). A re-run of the incremental model
inserts 0 new rows.

Tests: **27 passed** (`python -m pytest -q`) — seed determinism and
planted defects, staging dedupe, intermediate grain and idempotency,
mart row counts and reconciliation, every failing test's exact count,
PII/lineage/semantic-layer evaluation, monitors, CI gates and the
self-healing path (delete the newest month, re-run, it reloads).

## Honest limits

- SQLite stands in for Databricks / Postgres / BigQuery, and the models
  run through a small local runner instead of dbt Core / dbt Cloud.
  No dbt run, Databricks job, or cloud warehouse is involved, and the
  resume does NOT claim production dbt, Databricks, or BigQuery
  experience — the project demonstrates the patterns at project level,
  and the dbt depth gap stays flagged in the application package notes.
- Claim amounts ($2,000–$30,000) are partial-benefit claims, not full
  face-amount death payouts, so the claims ratio stays in a realistic
  band for the seeded premium history.
- The semantic layer evaluates metrics over SQLite marts; it is not a
  live dbt Semantic Layer / MetricFlow deployment. The self-healing
  step re-runs the local incremental load; it is not an agentic pipeline
  and no LLM is called anywhere.
- Freshness is measured on seeded ingest timestamps, not on an upstream
  pipeline's delivery time.

## Layout

```
src/
  yaml_lite.py      minimal YAML-subset parser (stdlib only)
  seed.py           deterministic synthetic insurance data + planted defects
  contracts.py      source contracts, source load, contract validation
  models.py         dbt-style model runner (ref/source, incremental watermark)
  quality.py        generic + singular data tests
  governance.py     PII checks, lineage, catalog generation
  semantic.py       MetricFlow-style metric validation + evaluation
  observability.py  freshness / volume / drift monitors
  ci.py             PR-review gates
  run.py            end-to-end run + reports
models/             7 SQL models + schema.yml (sources, models, tests, PII)
configs/            semantic_layer.yaml (5 governed metrics)
tests/              pytest suite
run_pipeline.py     entry point
output/             warehouse.db, CATALOG.md, MODELS.md, pr_review.txt,
                    insurance_analytics_report.json/.txt (generated)
```
