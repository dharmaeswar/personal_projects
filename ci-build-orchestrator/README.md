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
- **DevSecOps layer** (`ci_orchestrator/devsecops.py`) — secret
  scanning over build config and logs (AWS keys, tokens, private
  keys, password/API-key assignments; findings carry a masked
  excerpt, never the secret itself), dependency vulnerability checks
  against a seeded advisory table, reusable pipeline templates
  (paved roads: `python-service`, `node-web` — lint, test,
  security-scan, package, in order), an MCP-style capability
  registry (capabilities registered with required scopes, callers
  authorized by scope, every use counted for telemetry), and four
  security gates (secrets, vulnerabilities, policy, tests) whose
  verdicts decide whether a build may deploy.
- **Runner** (`ci_orchestrator/runner.py`) — runs a whole build:
  schedules steps, consults the cache, retries a failed step once,
  flags flaky-passed steps, triages failures, and emits a JSON
  report with the Prometheus metrics.
- **Release train** (`ci_orchestrator/release.py`, added Dec 9, 2026
  for a Software Engineer – Terminal Developer Productivity role) —
  staged rollout (1% → 10% → 50% → 100%) for SDK, Android-app and
  firmware artifacts, gated at every stage on a green build, flaky
  tests within budget and no open incidents; a failed gate halts the
  train with a named reason and the release rolls back to the previous
  version. Release velocity is computed from history: releases per
  week, mean days between releases, mean days from build-ready to full
  rollout.
- **Deploy stage** (`ci_orchestrator/deploy.py`, added Dec 8, 2026
  for a Senior Software Engineer – CICD role) — Terraform plan
  validation (a protected resource may only be deleted or replaced
  with approval; other destructive changes warn; unknown actions
  block), artifact promotion (an image moves staging → production
  only with a pinned digest and a passed scan), one deploy interface
  for GKE and EKS targets, and incident automation (a deploy to an
  unhealthy target fails and opens an incident; a plan blocked at
  validation never reaches a target and opens none).

- **Testfleet support** (`ci_orchestrator/testfleet.py`, added Dec 10, 2026
  for an Everpure Software Engineer, Hyperscale CI and Testfleet Support
  role) — a registry of testbeds and drives with explicit states
  (available / reserved / running / maintenance / quarantined / offline)
  and validated transitions; lease-based, all-or-nothing allocation that
  matches model, capacity, firmware and site so a CI job finds the right
  hardware on one testbed, with stuck reservations freed on lease expiry
  and failed drives quarantined instead of reused; Jenkins jobs generated
  from code (`generate_jenkins_job` / `render_jenkinsfile`, deterministic,
  so job changes are code diffs); an Ansible-style fleet inventory
  rendered from registry state that excludes quarantined/offline hosts;
  and Helm values for deploying a CI service to Kubernetes that refuse
  an unpinned `latest` image tag. Demo: `python run_testfleet.py`.
  Honest limits: synthetic local data, Python only — no real testbed,
  drive, Jenkins controller, Ansible run, or Go/Rust agent is involved,
  and no firmware or hardware experience is claimed.

## Run it

```bash
pip install -r requirements.txt   # pytest only; runtime is stdlib
python run_ci.py                  # demo monorepo build, writes build_report.json
python run_deploy.py              # demo deploy stage: GKE deploy, blocked plan, failed deploy + incident
python run_release.py             # demo release train: clean rollout to 100%, halted train + rollback, velocity
python run_testfleet.py           # demo testfleet allocation + generated Jenkinsfile + inventory
python -m pytest -q               # 81 tests
```

## Results (seeded, reproducible)

Demo build: 9 steps (lint, 2 compiles, 3 sharded unit-test steps,
integration, security scan, package) on 3 workers:

- Steps: 9, passed: 9, failed: 0
- Scheduled makespan: 690s; total step time: 1,095s (150s of step
  time saved by the cache skipping the unchanged `compile-web` step)
- Cached steps: `compile-web` (1 hit, 6 misses on first run)
- Flaky steps: `unit-shard-2` — failed on the first attempt, passed
  on retry, flagged flaky instead of failing the build
- Pass rate: 100%; mean step duration: 121.7s; p95: 240s;
  mean queue wait: 220.0s
- DevSecOps gates on the demo build: secrets **blocked** (1 planted
  example AWS key in the seeded config), vulnerabilities **blocked**
  (1 critical: urllib3 1.26.5, CVE-2023-43804), policy **passed**
  (pipeline matches the `python-service` template), tests **passed** —
  deploy not allowed. Capability registry: deployer authorized,
  read-only viewer denied, usage counted (1 allowed, 1 denied).

Deploy stage demo (`python run_deploy.py`): checkout-api deploys to
GKE on a clean plan (1 create + 1 update); orders-api is blocked at
validation (delete of a protected database without approval);
search-api fails against an unhealthy EKS target and opens
INC-0001 automatically. Promotions recorded: 2; incidents open: 1.

## Honest limits

- The deploy stage is a local model: plans, scan results and target
  health are supplied by the caller. No Terraform binary runs, no
  cloud account or registry is contacted, and no real incident is
  opened in any system.

- The scheduler runs on a simulated clock; no real workers,
  containers, or build agents are launched, and step durations are
  declared, not measured.
- The cache is in-memory and per-process; a real CI cache is a
  shared remote store with TTLs and garbage collection.
- Flaky detection needs run history; a test that has only ever
  failed reads as broken, and triage is keyword rules over log
  text, not a root-cause analysis.
- Outcomes in the demo are seeded, not observed CI history.
