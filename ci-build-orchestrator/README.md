# CI Build Orchestrator

A small continuous-integration build orchestrator in Python: it models
the platform side of CI — the part that decides what runs, where, in
what order, and whether a failure is worth failing the build over.

Built as a portfolio project for a Software Engineer, Engineering
Systems — Continuous Integration role (build reliability, test
execution, developer productivity, distributed job scheduling).
All data is synthetic and local; nothing here describes a real
company's CI system.

## The problem

A CI platform for thousands of engineers has to answer, for every
push: which steps can run now, which workers are free, which steps
are unchanged and can be skipped, which failing tests are flaky
rather than broken, and what actually caused a failure. Get any of
those wrong and engineers either wait on a slow queue or chase a
failure that was never their code.

## What it does

- **Build graph** (`ci_orchestrator/graph.py`) — steps declare
  dependencies; topological order is computed with Kahn's algorithm
  (alphabetical tie-break, so runs are reproducible). Cycles and
  unknown dependencies raise instead of hanging the build.
- **Scheduler** (`ci_orchestrator/scheduler.py`) — a priority
  scheduler over a fixed worker pool on a simulated clock: ready
  steps are picked by highest priority, then longest duration, then
  name, so long builds start early and the queue drains. No two
  jobs ever overlap on one worker.
- **Build cache** (`ci_orchestrator/cache.py`) — content-hash
  (SHA-256 over sorted input names and contents) cache: a step whose
  inputs are unchanged is skipped with duration 0. FIFO eviction,
  hit/miss counters, hit rate.
- **Flaky-test detection** (`ci_orchestrator/flaky.py`) — from run
  history a test is `stable-pass`, `broken` (fails every run) or
  `flaky` (passes and fails). Flaky tests are quarantined
  (non-blocking) instead of failing the build on every rerun.
- **Failure triage** (`ci_orchestrator/triage.py`) — keyword rules
  classify a failure from its log as `infra` (network, disk, memory,
  lost worker), `timeout`, `test` (assertion / non-zero exit) or
  `unknown`. Unknown is never guessed as a test bug.
- **Observability** (`ci_orchestrator/metrics.py`) — per-build
  pass rate, mean and p95 step duration, mean queue wait, exported
  as Prometheus-format gauges.
- **Runner** (`ci_orchestrator/runner.py`) — runs a whole build:
  schedules steps, consults the cache, retries a failed step once,
  flags flaky-passed steps, triages failures, and emits a JSON
  report with the Prometheus metrics.

## Run it

```bash
pip install -r requirements.txt   # pytest only; runtime is stdlib
python run_ci.py                  # demo monorepo build, writes build_report.json
python -m pytest -q               # 22 tests
```

## Results (seeded, reproducible)

Demo build: 8 steps (lint, 2 compiles, 3 sharded unit-test steps,
integration, package) on 3 workers:

- Steps: 8, passed: 8, failed: 0
- Scheduled makespan: 630s; total step time: 1,035s (150s of step
  time saved by the cache skipping the unchanged `compile-web` step)
- Cached steps: `compile-web` (1 hit, 6 misses on first run)
- Flaky steps: `unit-shard-2` — failed on the first attempt, passed
  on retry, flagged flaky instead of failing the build
- Pass rate: 100%; mean step duration: 129.4s; p95: 240s;
  mean queue wait: 172.5s

## Honest limits

- The scheduler runs on a simulated clock; no real workers,
  containers, or build agents are launched, and step durations are
  declared, not measured.
- The cache is in-memory and per-process; a real CI cache is a
  shared remote store with TTLs and garbage collection.
- Flaky detection needs run history; a test that has only ever
  failed reads as broken, and triage is keyword rules over log
  text, not a root-cause analysis.
- Outcomes in the demo are seeded, not observed CI history.
