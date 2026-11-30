# Worker Authoring Toolkit

A developer authoring and testing toolkit for serverless workers — the kind
of tooling the Cloudflare **Workers Authoring & Testing; Frameworks** team
builds (Greenhouse 8386684, Senior Systems Engineer). It covers the whole
authoring loop: scaffold a worker project, validate its config, bundle its
modules, run it locally with mocked bindings, test it, generate its CI
pipeline, and watch its operational health after it ships.

**Demo project. Synthetic data only. No real Cloudflare account, Workers
platform, or network call is used.** The JS/TS examples are templates and
fixtures; the toolkit itself is written in Python (Dharma's verified
language) and models the authoring toolchain's concepts — config validation,
module bundling, framework adapters, mocked bindings, test harness, CI
generation, metrics — at single-machine scale.

## Skills used

Only skills Dharma has verified: Python, Bash, Linux, SQL, PyTest,
Terraform, Kubernetes and EKS concepts, Jenkins, GitLab CI/CD, Git. The
posting's core languages — JavaScript and TypeScript, and the Cloudflare
Workers platform itself — are **not** verified skills and are flagged as gaps
in the application package, not claimed here. The design patterns transfer;
the languages do not.

## What it does

- **Config validation** (`workbench/config.py`) — validates a worker config
  (name, `.js`/`.ts` entry, compatibility date, routes, KV/queue bindings,
  CPU/memory limits). Duplicate routes or binding names, bad dates, and
  over-limit resources are errors; a caller can never build from a
  half-valid config.
- **Bundler** (`workbench/bundler.py`) — resolves a module graph into one
  ordered bundle: dependencies before importers, cycles and missing modules
  as errors, and a byte-size budget enforced before anything ships.
- **Framework adapters** (`workbench/frameworks.py`) — one handler interface
  for fetch-style, Hono-style, and Express-style handlers, including
  `:param` route matching, so local dev and tests run any framework's code
  the same way.
- **Mocked bindings** (`workbench/bindings.py`) — in-memory KV with TTL and
  prefix listing, and a FIFO queue with retry counts and a dead-letter list,
  so handlers run locally with the same binding shape as production.
- **Local dev server** (`workbench/devtools.py`) — dispatches requests with
  mocked bindings, records every invocation in metrics, marks the first hit
  per route a cold start, and turns a handler exception into a 500 instead
  of crashing.
- **Test harness** (`workbench/devtools.py`) — runs status/body/JSON
  expectations against the dev server and reports per-case failures with
  readable diffs.
- **CI generation** (`workbench/devtools.py`) — emits a GitHub Actions
  workflow (install, bundle, test, deploy). The deploy step is a placeholder
  requiring manual approval — generating CI never deploys anything.
- **Metrics dashboard** (`workbench/metrics.py`) — counts, error rate,
  cold-start rate, p50/p95/max latency from recorded invocations.
- **Scaffolding** (`workbench/scaffold.py`) — starter projects for fetch,
  Hono, and Express frameworks; refuses to overwrite an existing directory.
- **CLI** (`workbench/cli.py`) — `scaffold`, `validate`, `bundle`, `test`,
  `ci` subcommands.

## Run it

```bash
python3 run_demo.py
python3 -m pytest tests/ -q
python3 -m workbench.cli scaffold my-worker --framework hono --dir ./my-worker
python3 -m workbench.cli validate --config worker.toml
python3 -m workbench.cli ci --config worker.toml --stages install build test deploy
```

## Test results

- **43 tests, all passing** (pytest, Python 3.12): config validation (9),
  bundler (7), framework adapters (6), mocked bindings (8), metrics/dev
  server/test harness/CI (9), scaffolding (4), plus the end-to-end demo
  (`run_demo.py`) which scaffolds, validates, bundles, serves, tests, and
  generates CI in one run.

## Honest limits

- Single-process, in-memory mocks: no real edge runtime, no global
  replication, no real KV/queue durability, no real cold-start behaviour.
- The bundler resolves relative JS/TS imports by text, not a real module
  graph: no tree-shaking, no minification, no source maps, no TypeScript
  type-checking.
- The CI deploy step is a placeholder; nothing here deploys to any platform.
- Written in Python, not JavaScript/TypeScript — the posting's languages —
  so it demonstrates the tooling design, not production Workers code.
- All data is synthetic; nothing describes real Cloudflare traffic,
  customers, or systems.
