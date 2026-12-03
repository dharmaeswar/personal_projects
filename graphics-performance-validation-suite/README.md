# Graphics Performance Validation Suite

A Python harness for graphics performance content validation: it builds
performance test content, measures and post-processes performance
statistics across environments, runs automated triage to flag
regressions and point at the likely bottleneck, and publishes indicator
charts showing current health and long-term trends.

Built for the Intel Graphics Performance Content Validation Engineer role
(JR0289422, Folsom CA): the JD asks for development, delivery and
execution of performance test content; accurate measurement and
post-processing of key performance statistics across multiple
environments; automated triage scripts for performance bottleneck
analysis; debugging performance test failures with architecture/design
teams; and indicator charts of model health and trends. This project is
a hands-on, end-to-end version of that workflow at small scale.

## What it does

- **Test content** (`graphics_perf_validation/content.py`) — four synthetic
  graphics workloads (light / medium / heavy / stress scenes: triangles,
  fragments, ALU ops per fragment, memory traffic) and three environment
  profiles (integrated / discrete / data center) with vertex throughput,
  fragment throughput, and memory bandwidth.
- **Measurement** (`graphics_perf_validation/measurement.py`) — a transparent
  cost model (vertex + fragment + memory + fixed setup) turns a workload
  and an environment into frame times; repeated runs with seeded jitter
  are post-processed into mean, median, p50/p95/p99, min/max, standard
  deviation, and frames/sec, with the cost breakdown kept for triage.
- **Triage** (`graphics_perf_validation/triage.py`) — compares current p95
  against a baseline and flags a regression past a 5% threshold, then
  classifies the likely bottleneck (vertex/setup, fragment compute,
  memory bandwidth, or mixed) from the cost breakdown shares.
- **Indicators** (`graphics_perf_validation/indicators.py`) — a health
  table (mean frame time vs the 16.7 ms / 60 fps budget, pass/fail) and
  trend series (p95 over runs, least-squares slope, plain-words
  direction), exported as JSON and CSV plus SVG line charts.

## Run it

```bash
python3 run_demo.py            # prints the stats matrix, triage, and health summary
python3 -m pytest tests/ -q    # tests
```

Demo output (seeded): 12 workload/environment cells measured at 25 reps
each; the injected 15% slowdown on heavy/discrete is flagged as a
regression (+~15% p95) and classified fragment compute-bound, while the
other cells pass triage. Reports land in `demo_out/` (health.json,
health.csv, trends.json, trend SVGs).

## What this is not

- No real GPU hardware is measured: frame times come from a documented
  cost model over synthetic workloads, not from a driver, profiler, or
  hardware counter. The numbers are reproducible, not silicon results.
- No DirectX, OpenCL, Vulkan, or graphics API is used, and no RTL is
  touched — those are preferred qualifications in the JD and remain gaps.
- The triage bottleneck call is a cost-share heuristic, not a root-cause
  diagnosis; real debugging still needs architecture/design teams and
  hardware data. All demo and test data is synthetic and seeded.
