# PostgreSQL Reliability Automation

Demo project: health checks, backup verification, and failover/DR drill
planning for PostgreSQL-style database reliability work, plus Terraform
examples for an AWS RDS PostgreSQL instance.

**Honest disclaimer: demo project, synthetic snapshots only, no live
database.** All metrics, backup files, and drill steps are synthetic.
Nothing here connects to a real PostgreSQL server, RDS instance, or
production system.

## What it does
- `dbre/health.py` — health checks over a synthetic metric snapshot
  (connection saturation, replication lag, transaction wraparound
  headroom, bloat ratio, backup freshness) returning pass/warn/fail
  against stated thresholds.
- `dbre/backup.py` — backup verification: writes a synthetic backup
  file with a JSON manifest (SHA-256 checksum + byte size) and verifies
  a backup against its manifest.
- `dbre/drill.py` — failover/DR drill planner: builds a 7-step drill
  plan with RPO/RTO targets and a drill report that blocks the drill
  when any health check fails.
- `run_checks.py` — CLI runner tying all three together.
- `terraform/` — IaC examples only (not applied): AWS RDS PostgreSQL
  instance with backup retention, a parameter group, and enhanced
  monitoring.

## Run
```bash
python run_checks.py
python -m pytest tests/ -q
```

## Update (Dec 15, 2026) — migrations and index advice

Added for a CPE-style internal-platform role (PostgreSQL schema,
migrations, indexing, backup ownership):

- `dbre/migrations.py` — versioned schema-migration planner over
  synthetic migration records: validates ascending/unique versions,
  sequence gaps, irreversibility (missing `down_sql`) and destructive
  steps (`DROP`/`TRUNCATE` blocked until explicitly allowed); plans
  pending migrations from an applied-version set with an optional
  target cap; builds newest-first rollback plans that fail loudly on
  irreversible steps. Also an index advisor: from synthetic query
  stats (seq scans, row estimate, distinct values) it recommends
  `CREATE INDEX CONCURRENTLY` DDL only for hot, large, selective
  columns and explains every skip; plus pgvector HNSW index DDL
  generation (cosine/L2/inner-product) for embedding columns.
  Generated DDL is text for review — nothing is executed.
- `tests/test_migrations.py` — 11 tests; full suite now 21 passed.
