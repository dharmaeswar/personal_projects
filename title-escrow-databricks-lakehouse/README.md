# Title & Escrow Databricks Lakehouse

The data platform a Data Engineer II on First American's global title
operations team would build: a medallion lakehouse for title orders,
escrow closings, county recordings and property parcels on Azure
Databricks — Delta Lake MERGE upserts with SCD Type 2, schema evolution,
time travel and Change Data Feed, Auto Loader bronze ingest, Databricks
SQL gold marts, a RAG feature pipeline, a Lakebase-style operational
store, and Unity Catalog-style PII masking and lineage.

Built for the First American Title — Data Engineer II (Remote, Req
R059663, Nov 2026) application: the JD asks for Azure Databricks (Delta
Lake, Lakebase, Unity Catalog, Lakeflow pipelines/jobs, Auto Loader,
Databricks SQL), batch + streaming pipelines, CDC/SCD/incremental
processing, data modeling including RAG feature pipelines, CI/CD as code,
observability, and PII protection/lineage.

**All data is synthetic and seeded (seed 42).** No real title order,
borrower, parcel, or county-recording data is used, and nothing here is
a claim about any real person, property, or transaction.

## Runs locally, without a Spark cluster or an Azure subscription

Databricks, Spark, and Azure are not installed here, so the pipeline runs
locally with pandas + Parquet and the operational store with SQLite. It
does **not** pretend a cluster or cloud run happened. Every pandas
operation names the Databricks operation it mirrors, so the same code
maps one-to-one onto a real Databricks job; the Terraform in `infra/` is
plan-only and provisions nothing. `requirements.txt` lists pandas,
pyarrow, numpy, pytest.

## Spark / Databricks mapping

| This project (pandas) | Databricks / Spark equivalent |
|---|---|
| `ingest_batch` — checkpointed file pickup, skip if seen | Auto Loader (`cloudFiles`) with checkpoint location; exactly-once |
| `DeltaTable.append` | `df.write.format("delta").save(...)` / `INSERT INTO` |
| `DeltaTable.merge` — matched update / not-matched insert | `MERGE INTO ... WHEN MATCHED THEN UPDATE / WHEN NOT MATCHED THEN INSERT` |
| SCD Type 2 in `merge` (`_valid_from`, `_valid_to`, `_is_current`) | SCD Type 2 via MERGE close-out + insert, as the JD's SCD pattern asks |
| New column accepted on append/merge, old rows backfilled null | `mergeSchema` / `ALTER TABLE ADD COLUMN` (schema evolution) |
| `DeltaTable.read(version=n)` | `SELECT ... VERSION AS OF n` (time travel) |
| `DeltaTable.changes(a, b)` | Delta Change Data Feed (`readChangeFeed`) |
| `DeltaTable.optimize(zorder_by="parcel_id")` | `OPTIMIZE ... ZORDER BY (parcel_id)` |
| `_delta_log.json` per table | Delta transaction log |
| `gold.py` group-bys | Databricks SQL gold marts |
| `rag_features` — hashed token features (64-dim) | Feature pipeline feeding Vector Search / RAG; features are hashed bag-of-words, **not embeddings** |
| `serving.py` SQLite store + index + point-in-time restore | Lakebase (managed PostgreSQL): synced tables, point-in-time restore |
| `apply_masks` — borrower name masked, SSN last-4 SHA-256 hashed | Unity Catalog column masks / row filters |
| `Lineage` JSONL log | Unity Catalog lineage |
| `pipelines/title_daily.json` + `pipeline.py` retry-once steps | Lakeflow Jobs / Declarative Pipelines with retry policy |
| `run_metrics.json` per run | Observability: run metrics, alerting on DQ failure |

## What it does

1. **Generate** (`title_lakehouse/generate.py`) — seeded title orders,
   escrow closings, parcels and county recordings for 5 business days
   (Nov 16–20, 2026): 60 orders, 60 escrow, 60 parcels, 40 recordings.
   Planted defects: 3 duplicate order rows, 2 missing parcel IDs, 1
   negative loan amount, 2 recordings for unknown orders. Plus a day-2
   CDC feed (5 updates, 4 inserts, 1 delete of a cancelled order) and a
   day-3 CDC feed (3 updates, 2 inserts) that adds a brand-new column,
   `wire_fraud_hold_flag`.
2. **Bronze** (`ingest.py`) — Auto Loader-style ingest into Parquet
   partitioned by `arrival_date`, tracked by a checkpoint file so a
   re-run skips already-seen files. Bad rows are quarantined with a
   reason, never silently dropped.
3. **Silver** (`ingest.py: build_silver`) — `dim_title_order` as an SCD
   Type 2 Delta table fed by the CDC MERGEs; `fact_escrow`,
   `fact_recording` (referential-integrity checked), `dim_parcel`.
4. **Gold** (`gold.py`) — `daily_closing_volume` (by close date, state,
   product), `title_defect_rate` (by county), `escrow_aging` (days-open
   buckets), `rag_features` (64-dim hashed token features per order for
   title search / RAG).
5. **Serving** (`serving.py`) — the current title-order dimension synced
   into an indexed operational store with PII masked, plus point-in-time
   restore from any silver version.
6. **Governance** (`serving.py`) — column masks + a lineage log for
   every write.

## Demo run (seed 42, Nov 29, 2026)

- Bronze: 60 orders written, 4 quarantined (2 missing parcel, 1
  negative loan amount, 1 duplicate); 60 escrow, 60 parcels, 42
  recordings written; replay of `orders_day1.csv` skipped by checkpoint.
- Silver: `dim_title_order` 74 rows across versions 0–2 (60 base + 5
  day-2 updates + 4 inserts + 3 day-3 updates + 2 inserts, 1 delete
  closed out); 65 current rows; `wire_fraud_hold_flag` schema-evolved in
  on day 3. `fact_escrow` 59 rows; `fact_recording` 39 rows, 3
  quarantined (2 unknown orders + 1 for the cancelled order T-10011).
- Gold: 40 daily-closing rows; total loan $32,405,033.64 reconciles
  exactly to silver current orders (difference 0.0); overall title
  defect rate 10.77% across 12 counties; 6 escrow-aging rows; 65 RAG
  feature rows, 64-dim.
- Serving: 65 rows synced; point lookup for T-10001 returns the masked
  record in <1s; point-in-time restore to version 0 brings back 60 rows
  including the later-cancelled T-10011.
- Time travel: version 0 = 60 rows, version 1 = 69, version 2 = 74;
  Change Data Feed v0→v1 surfaces the 4 new orders T-10100–T-10103.

## Honest limits (stated here and in the code)

- Data is synthetic and seeded; the demo is ~200 rows, not production
  title volume. The patterns (MERGE, SCD2, quarantine, reconciliation)
  are the same at that scale; the volume is not proven here.
- Parquet is real (pyarrow); Delta Lake, Lakebase, Unity Catalog,
  Lakeflow and Auto Loader are the stated production targets, not
  runtimes used here — the delta log is JSON bookkeeping, the operational
  store is SQLite, not managed PostgreSQL. The resume does NOT claim
  production Delta Lake, Lakebase, Unity Catalog, or Lakeflow experience.
- RAG features are deterministic hashed token counts, not embeddings and
  not a Vector Search index.
- The Terraform in `infra/` is plan-only and provisions nothing.

## Tests

`.venv/bin/python -m pytest tests/ -q` in this directory:
**34 passed, 0 failed** (Dec 9, 2026; 29 earlier + 5 new Snowflake-export tests).

## Added Dec 5, 2026 — AI-ready layer (Greystar Senior Data Engineer, AI & Data Platform)

The JD asks for AI-ready data infrastructure: MCP integrations, embedding
pipelines, feature stores, and data-quality frameworks on Databricks. This
project now adds that layer on top of the certified gold tables, without
changing the lakehouse underneath:

- **Embedding index** (`title_lakehouse/embeddings.py`) — one L2-normalised
  64-dim vector per current order, stored as the `gold/order_embeddings`
  Delta table (the feature store). Vectors are deterministic hashed token
  features, not learned embeddings; cosine-similarity top-k search over
  them is the Vector Search pattern.
- **Data-quality framework** (`title_lakehouse/data_quality.py`) — 7 named
  checks with pass/fail verdicts: completeness, uniqueness, referential
  integrity, loan-amount range, close-date freshness, defect-rate anomaly
  vs the 10% baseline, and gold-to-silver loan-total reconciliation. A
  failed check blocks the gold step in `pipelines/title_daily.json`.
- **MCP server** (`title_lakehouse/mcp_server.py`) — JSON-RPC 2.0 over stdio,
  stdlib only: `initialize` handshake, `tools/list`, `tools/call` with JSON
  Schema validation. Four tools: `search_orders`, `get_daily_closing_volume`,
  `get_data_quality_report`, `get_order_lineage`. Tools read only gold
  tables, the embedding index and the DQ report — never bronze or raw PII.
- **Pipeline step** — `pipeline.run_all` now ends with an `ai_ready` step
  that builds the index, runs the DQ checks and writes `ai_ready_report.json`.

## AI-ready demo run (seed 42, Dec 5, 2026)

- Embedding index: 65 vectors, 64-dim, all unit length; an order's own text
  ranks it first (score > 0.5).
- DQ framework: 7/7 checks pass — 0 missing parcel IDs, 0 duplicate order
  IDs, 0 orphan escrow rows, 0 non-positive loans, latest close 2026-11-20
  (0 days stale), defect rate 10.77% vs 10% baseline, gold-to-silver loan
  reconciliation difference 0.00.
- MCP demo (`run_ai_ready.py`): `search_orders` "condo purchase Harris"
  returns T-10030 (0.5), T-10034 (0.3651), T-10036 (0.3482);
  `get_daily_closing_volume` for TX returns 4 rows; `get_data_quality_report`
  returns overall pass. Calls before `initialize` are refused (-32600); bad
  arguments are rejected with -32602; unknown methods with -32601.

## Added Dec 9, 2026 — Snowflake delivery (U.S. Bank Senior Data Products & Delivery Engineer, Req 2026-0037343)

The JD asks for data products delivered across Databricks and Snowflake.
This project now adds the Snowflake leg on top of the same gold tables,
without changing the lakehouse underneath:

- **Snowflake export** (`title_lakehouse/snowflake_export.py`) —
  `export_gold_to_snowflake(gold_dir, out_dir)` reads the three tabular gold
  marts (`daily_closing_volume`, `title_defect_rate`, `escrow_aging`),
  writes one Snowflake-ready CSV per mart, and emits `snowflake_load.sql`
  with `CREATE OR REPLACE TABLE` + `COPY INTO` statements for the named
  stage `@title_lakehouse_stage`. Each mart is reconciled: CSV rows must
  equal gold rows (difference 0), and a `manifest.json` records the counts.
- **Skipped honestly** — the `rag_features` mart is not exported: its
  list-valued `features` column has no clean CSV form, and Snowflake
  consumers do not need it. The skip and its reason are in the manifest.
- **No live Snowflake connection** — the CSVs and SQL are the loadable
  artefacts; nothing here pretends a Snowflake load ran.

## Snowflake demo run (seed 42, Dec 9, 2026)

- `daily_closing_volume`: 40 gold rows → 40 CSV rows, diff 0.
- `title_defect_rate`: 12 gold rows → 12 CSV rows, diff 0.
- `escrow_aging`: 6 gold rows → 6 CSV rows, diff 0.
- `snowflake_load.sql`: DDL + COPY INTO for all 3 marts; export is
  byte-identical across repeated runs.
