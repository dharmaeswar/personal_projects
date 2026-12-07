# Geospatial Map Data ETL & Validation Pipeline

A portfolio project for the **Rivian and Volkswagen Group Technologies —
Senior Geospatial Data Science Engineer** application (Req
313c9d01-8da3-4e23-b588-21095cc50c5c, Irvine, CA). It models the core of the
role's work: ingest multi-source map data, normalise two schemas into one,
conflate the same road arriving from both sources, validate topology and
data quality, and write production-ready map artifacts plus a QA report.

**All data is synthetic and seeded (seed 42).** No real map data, no real
supplier feed, nothing from a real vehicle fleet. Street names label a
fictional grid near Irvine, CA.

## What it does

- **Generate** — 15 OSM-style segments and 12 vendor/Overture-style
  segments for the same 10-road fictional grid, plus planted defects
  (zero-length, invalid coordinate, dangling spur, out-of-range speed,
  duplicate geometry).
- **Ingest / normalise** — OSM tags (`highway`, `maxspeed_mph`) and the
  vendor schema (`theme`/`class`/`subtype`, GERS-style ids) map onto one
  common schema, the way a Spark SQL `SELECT ... AS ...` would do it.
- **Conflate** — the same road from both sources merges when names match
  and an endpoint lies within 30 m (the ST_DWithin idea); the merged
  record keeps vendor geometry and records both source ids for lineage.
  10 of 10 shared roads conflate.
- **Validate** — six checks: invalid coordinate, zero length, duplicate
  geometry, dangling endpoint (endpoint within 100 m of another road's
  geometry — crossings happen mid-segment, so endpoint-to-endpoint alone
  is not enough), speed out of range, missing name. Failures are
  quarantined with reasons; the rest pass.
- **Write** — partitioned Parquet (GeoParquet-style: a WKB `geometry`
  column plus WKT, one file per source partition) and a `qa_summary.json`
  pass/fail report, plus a `quarantine.csv` with reasons.

## Result on the seeded data

27 rows ingested → 10 conflated pairs → 17 merged rows → **12 passed,
5 quarantined** (one of each: zero-length, invalid coordinate,
speed-out-of-range, duplicate geometry, dangling endpoint).
26,896.8 m of validated road length written across 3 Parquet partitions.

## Run it

```bash
python3 -m pytest -q        # 28 tests, all passing
python3 run_pipeline.py out # writes out/source=*/part-00000.parquet,
                            # out/qa_summary.json, out/quarantine.csv
```

Runs locally with pandas + pyarrow. It mirrors Databricks / Spark SQL /
GeoParquet concepts (partitioned Parquet, schema mapping, distributed-ETL
shape) but does **not** run on a Spark cluster and does **not** use a live
PostGIS database — the spatial operations (length, WKB/WKT, endpoint
proximity, connectivity) are small pure-Python helpers with tests. That
PostGIS depth is a gap against the role, stated plainly here and in the
application notes; the pipeline shows the ETL, conflation and validation
thinking, not production PostGIS tuning.

## Known limitation

Cross-source dedup is by name + endpoint proximity, and the merged record
keeps vendor geometry. An OSM-only duplicate of a road whose OSM copy was
already conflated survives as its own row, because its geometry differs
from the merged vendor geometry — the WKT duplicate check does not catch
it. A production version would dedup on shared endpoints + name after
conflation, not on exact geometry.

## What is inside

```text
mapdata/
  generate.py   Seeded synthetic OSM + vendor road segments
  geometry.py   Haversine length, bbox, WKT/WKB LineString, endpoint
                proximity and point-to-segment connectivity
  ingest.py     Schema normalisation to one common schema
  conflate.py   Same-road merging across sources, with lineage
  validate.py   Six data-quality checks + quarantine + summary counts
  pipeline.py   End-to-end run: ingest -> conflate -> validate -> Parquet
run_pipeline.py CLI runner printing the QA summary
tests/          Pytest suite: geometry, ingest/conflate, validation, pipeline
```
