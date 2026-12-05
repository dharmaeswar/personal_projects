# ML/AI Metrics Framework

A metrics framework for ML/AI software performance — the kind of
tooling a team builds so many developers can measure the same thing
the same way: a **C++ core** that collects counters, gauges,
histograms and timers at high speed, **Python bindings** for that
core, a **time-series store** in SQL, **pandas analysis** of the
series, **online monitoring** against thresholds and baselines, and
**SVG charts** for the report.

Built as a portfolio project for the **General Motors — ML/AI
Software Engineer, C++ Metrics Frameworks** application
(Req JR-202517415, San Francisco / Mountain View / Sunnyvale CA):
scalable software used by many developers, Python and C++ in a
production-style workflow (unit testing, code review shape,
algorithm design, debugging), automation scripts in Python and Bash,
time-series analysis and online performance monitoring.

**All data is synthetic and seeded.** Nothing here measures a real
service, vehicle, or model. There is no ROS, BigQuery, DuckDB,
Airflow, or DBT in this project — the store is SQLite, the charts
are hand-built SVG, and the orchestration is a Bash script — and the
README says so rather than claiming tools that are not used.

## What it does

- **C++ core** (`cpp/metrics.h`, `cpp/metrics.cpp`) — thread-safe
  registry: counters, gauges, histograms with exact percentiles
  (nearest-rank p50/p90/p95/p99), and steady-clock timers. Plain C
  ABI, no dependencies beyond the standard library.
- **Python bindings** (`mlmetrics/bindings.py`) — the C++ core loaded
  through `ctypes` (`libmetrics.so`, built by
  `scripts/build_cpp.sh`); `Metrics` is a context manager with
  `counter_inc`, `gauge_set`, `histogram_observe`, `timer_start` /
  `timer_stop`, and `snapshot()` returning a parsed dict.
- **Time-series store** (`mlmetrics/store.py`) — SQLite with one
  `samples` table (metric, timestamp, value, release, service,
  host); parameterised inserts and queries, per-metric and
  per-release series, SQL-side count/min/max/mean.
- **Analysis** (`mlmetrics/analysis.py`) — pandas describe
  (mean/std/min/p50/p90/p95/p99/max), rolling statistics over a time
  window, and a two-window comparison that only calls a move a
  regression when the mean shifts by more than 10%.
- **Online monitoring** (`mlmetrics/monitor.py`) — per-metric warn /
  critical thresholds checked against live snapshots, and a
  baseline-vs-current regression check that reports "inconclusive"
  instead of a verdict when either side has fewer than 30 samples.
- **Plotting** (`mlmetrics/plot.py`) — time-series line charts as
  dependency-free SVG, with an optional threshold line.
- **CLI** (`mlmetrics/cli.py`) — `collect` / `analyse` / `monitor`
  subcommands; `monitor` exits 1 on a regression so it can gate CI.
- **Automation scripts** — `scripts/build_cpp.sh` (Bash: compile the
  shared library) and `scripts/run_pipeline.sh` (Bash: build, collect
  two releases, analyse, monitor, write a chart).

## Results of a run (`python run_demo.py`)

```
v1.1: C++ p50=83.4ms p95=103.8ms count=500
v1.2: C++ p50=86.6ms p95=110.2ms count=500
v1.1: stored n=500 mean=82.3ms p95=103.9ms
v1.2: stored n=500 mean=86.3ms p95=110.2ms
v1.2 vs v1.1 baseline: no significant change (mean change 4.8%)
chart written to demo_out/latency_v1.2.svg
```

The C++ histogram percentiles and the pandas percentiles agree to
within sampling (the C++ core uses nearest-rank; pandas uses linear
interpolation), which is itself a check that the binding round-trips
the data correctly.

## Usage

```bash
pip install -r requirements.txt
bash scripts/build_cpp.sh

# Full pipeline (build, collect v1.1 + v1.2, analyse, monitor, chart)
bash scripts/run_pipeline.sh

# Or step by step
python -m mlmetrics.cli collect --db metrics.db --release v1.2 --n 500
python -m mlmetrics.cli analyse --db metrics.db --metric inference_latency_ms \
    --release v1.2 --chart latency.svg --threshold 120
python -m mlmetrics.cli monitor --db metrics.db --metric inference_latency_ms \
    --baseline v1.1 --current v1.2
```

## Tests

```bash
python -m pytest tests/ -q
```

21 tests: C++ core via the bindings (counter accumulation, gauge
last-value-wins, exact histogram percentiles, timer elapsed time,
unknown-handle no-op, empty snapshot), the SQLite store (ordering,
release/window filters, summary), pandas analysis (percentiles,
regression vs noise vs improvement, rolling windows), the monitor
(threshold levels, snapshot checks, regression sample floor), and
the SVG plotter. No network access.

## Honest limits

- The C++ core keeps every histogram sample in memory, so it fits
  development-scale runs, not unbounded production streams; a
  production version would use fixed buckets or reservoir sampling.
- Percentiles are exact nearest-rank in C++ and linear-interpolated
  in pandas, so the two disagree by a fraction of a millisecond on
  the same data — both numbers are reported, neither is hidden.
- The "inference service" is a seeded random generator, not a real
  model server; the framework measures whatever feeds it, real or
  synthetic.
- No ROS, BigQuery, DuckDB, Airflow, or DBT: the store is SQLite,
  charts are hand-built SVG, and orchestration is a Bash script.
