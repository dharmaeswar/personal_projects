# Ocean Buoy Data Pipeline

A role project for the **Tetra Tech — Software Engineer I, Ocean Science
(Req 58228)** application: an end-to-end Python pipeline that ingests
ocean buoy observations, runs ocean-data quality control, stores them in
a columnar chunk store, and serves daily summaries and observations
over a small HTTP API.

**All data is synthetic and seeded.** No real buoy feed is contacted
and nothing here describes Tetra Tech's real systems.

## What it does

- **Ingestion** (`buoy_pipeline/ingest.py`) — parses NDBC-style buoy
  records (dicts or CSV rows) into validated observations: wave height
  and period, wind speed and direction, air and sea temperature,
  salinity. Bad rows are collected as parse errors instead of aborting
  the batch; missing measurements (`"MM"`) become `None`.
- **Quality control** (`buoy_pipeline/qc.py`) — the standard ocean-data
  QC ladder: range checks against plausible physical limits, spike
  tests against the previous sample, and stuck-sensor tests over six
  identical consecutive values. Flags are attached to the observation;
  nothing is deleted, so flagged data stays reviewable.
- **Columnar store** (`buoy_pipeline/store.py`) — one chunk per station
  per day, one file per column plus a manifest with schema, row count,
  and QC summary. This is the same layout a Parquet dataset uses
  (column files partitioned by station and day); a real deployment
  swaps the JSON column files for Parquet files and the manifest for a
  Zarr-style store, with no change to the schema or the query API.
- **Analysis** (`buoy_pipeline/analysis.py`) — daily summaries from
  QC-passing rows only (mean/max wave height, mean sea temperature,
  max wind, completeness against the 144-sample daily cadence, QC pass
  rate) and anomaly counts by flag kind.
- **HTTP API** (`buoy_pipeline/api.py`) — stdlib-only service:
  `GET /buoys`, `GET /observations?station=&from=&to=`,
  `GET /daily-summary?station=&date=`, `POST /ingest`. Same routes and
  payloads a JavaScript/React front end and API service would use.
- **Orchestration** (`buoy_pipeline/service.py`) — `process_batch`:
  ingest → QC → store → summary, one report per batch.

## Run it

```bash
pip install -r requirements.txt
python run_demo.py            # seeded demo: 2 buoys, 2 days, injected defects
python -m pytest tests/ -q    # 30 tests
python -m buoy_pipeline.api data 8080   # start the API
```

The demo seeds two Pacific buoys (46029 Columbia River Bar, 46050
Stonewall Bank) and injects four known defects — an out-of-range wave
height, a sea-temperature spike, a stuck sea-temperature sensor, and a
missing salinity value — plus one unparseable record, so the QC flags
and the parse-error path are all exercised end to end.

## Honest limits (stated in the README)

- The implementation is **Python with the standard library only**,
  mirroring the role's Python/JavaScript/React stack. The API is a
  stdlib HTTP service standing in for the production web application;
  no React front end is faked here, and no JavaScript runs in this
  repo. JavaScript/TypeScript and React are on Dharma's verified
  record (Xplorer React/Vite UI) and are claimed on the resume from
  that work, not from this project.
- The columnar store writes JSON column files in a Parquet-style
  layout; it does **not** write real Parquet or Zarr files (no pyarrow
  or zarr dependency in this sandbox). Parquet/Zarr are therefore a
  **gap** on the resume — the project documents the mapping, but
  production Parquet/Zarr experience is not claimed.
- No Docker, Terraform, Ansible, Grafana, or cloud deployment is in
  this repo; the service is a single process with a file store, ready
  to containerize. Docker, Kubernetes, Terraform, Jenkins, and AWS
  are verified on Dharma's record and claimed from that work.
- No physical server or data-center hardware work is in this repo;
  hands-on hardware support is a **gap** on Dharma's record and is not
  claimed on the resume.
- Rust and Go are **gaps** — not on Dharma's verified record, not used
  here, not claimed on the resume. Mapbox/Leaflet are also a **gap**:
  the API returns station locations, but no web-mapping code is in
  this repo.
- The seeded buoy values are synthetic (seeded `random`), not real
  NDBC observations; ranges and QC thresholds follow NDBC practice.
