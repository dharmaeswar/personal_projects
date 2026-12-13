# AV Sensor Data Lakehouse

A portfolio project for the **Uber — Software Engineer II, Data
Infrastructure, AV Labs** application (job 305858, Sunnyvale, CA). It
models the core of the role's work: the data infrastructure that ingests,
stores and indexes petabyte-scale multimodal sensor data (camera, lidar,
radar, IMU, GNSS, vehicle telemetry) from the fleet — with the
correctness guarantees the JD calls out: correct under retries,
reprocessing and backfills.

**All data is synthetic and seeded.** No real vehicle, sensor or driving
data is used, and nothing here describes a real Uber system. There is no
live Spark, Ray, Flink, Parquet, Iceberg, Delta Lake, object storage or
Prometheus/Grafana here: the layout models their partitioning, statistics
and versioning, the batch job models their scheduling logic, and the
metrics module models their observability — all in plain Python (standard
library only, plus pytest) so the behaviour can be tested end to end.

## Problem statement

AV Labs turns real-world operations into high-quality data for autonomous
partners, and the hard problem is the data race: rare, long-tail driving
data at a scale no one else can match. That data only helps if the
infrastructure behind it is right:

- **Ingest** — raw vehicle recordings arrive per sensor at very different
  rates (IMU 200 Hz, camera 30 Hz, GNSS 1 Hz) and must land query-ready,
  correctly, even when a write fails halfway and the client retries.
- **Layout** — data must be laid out, versioned and indexed on object
  storage so reads stay fast as the lake grows: partition by date /
  vehicle / sensor, keep per-file row-group statistics (min/max
  timestamp, checksum) for pruning, and compact small files.
- **Contracts** — heterogeneous sensor and telemetry data needs schemas
  and data contracts that evolve safely: optional fields are minor
  versions, required fields and removals are major versions.
- **Batch compute** — large batch workloads over the lake need measured
  throughput, cost and failure behaviour, with per-task retries.
- **Operability** — metrics, alerting and well-tested code own the health
  of what is built: ingest lag, batch failure rate, quarantine rate.

## What is inside

```
lakehouse/
  recording.py      Synthetic multimodal recordings (6 sensors, seeded)
  schemas.py        Versioned schema registry + data contracts + evolution
  layout.py         Partitioned file layout, manifest, pruning, compaction
  ingest.py         Idempotent ingest, retries, quarantine, backfill
  compute.py        Partitioned batch jobs: retries, throughput, cost
  observability.py  Counters/gauges/histograms + alert rules
run_demo.py         End-to-end demo: ingest, backfill, compact, batch job
tests/              Pytest suite covering every module
```

## Run it

```bash
python3 run_demo.py
python3 -m pytest -q
```

## Results of a run (`python3 run_demo.py`)

```
rec-1: 16,184 rows, 525.0 MB, 0 quarantined, 0 retries
rec-2: 16,183 rows, 523.9 MB, 0 quarantined, 0 retries
rec-3: 16,161 rows, 524.9 MB, 0 quarantined, 0 retries
re-ingest rec-1: duplicate=True, files_written=0
backfill done; IMU compacted into 35,812 rows (date=2026-12-04/vehicle=veh-01/sensor=imu/part-compacted-v2.jsonl)
batch job: 16 tasks, 48,528 rows, 199,704 rows/s, $0.0004, retries=0
manifest: 48,528 rows, 1573.8 MB live
alerts firing: []
```

## Honest limits

- No production Spark, Ray, Flink, Parquet, Iceberg or Delta Lake work is
  claimed: the author has used PySpark and Databricks in his roles and
  hackathons, and this project models the same layout/compute ideas in
  plain Python. The resume does not claim production use of those systems.
- No ROS 2, MCAP, point-cloud or robotics sensor-data experience is
  claimed: the sensor streams here are synthetic payloads shaped like the
  JD's sensor list, not real robotics data. That gap is stated plainly in
  the application notes.
- No real AV employment is claimed: this is a portfolio project built for
  this application, stated as such.


## Semantic enrichment extension (Uber AV Labs Platform, req 305890)

Added Dec 10, 2026: `lakehouse/semantics.py` models extracting semantic
tags from synthetic scene descriptors, mining rare long-tail edge cases
by tag rarity (near-miss, occluded pedestrian, unprotected left,
construction zone), scoring evaluation-dataset coverage against required
tags, and greedy set-cover selection of a compact eval set. Tests in
`tests/test_semantics.py`. Honest scope: synthetic descriptors only; no
perception model, computer vision, C++, onboard system, or real driving
data is claimed.

## Edge capture extension (GM — Software Engineer, AV Data Collection)

Added Dec 12, 2026 for the GM application (JR-202625246, Sunnyvale CA).
`lakehouse/edge_capture.py` models the vehicle-side collection decisions:
trigger-based scenario selection (keep frames around hard-brake /
near-miss / disengagement events, drop routine driving), privacy-zone
redaction, size-bounded packages sealed with SHA-256 manifest checksums,
and a bandwidth-budgeted offload queue with retry and loss accounting.
8 new tests in `tests/test_edge_capture.py` (44 total pass).

**Honest scope:** plain Python model of collection logic on synthetic
frames. No embedded Linux, QNX, RTOS, IPC, or vehicle-bus code, and no
real driving data — embedded/QNX experience is a gap, not claimed here.
