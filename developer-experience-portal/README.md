# Developer Experience Portal

An internal developer portal for a software-delivery ecosystem, built as a
role project for a Senior Software Engineer (Developer Experience /
Builders Enablement) role: a service catalog, software templates, a plugin
registry, CI/CD quality gates, and SLO checks. It models the Backstage-style
platform side of the JD — the part that gives every engineering team one
catalog, one way to scaffold a service, and one release gate — in plain
Python with no framework and no real company data.

**Demo project. Synthetic data only.** Nothing here describes a real
company's platform, real services, or real incidents.

## What it does

- **Service catalog** (`devex_portal/catalog.py`) — register services with
  one owner team, lifecycle (`experimental` / `production` / `deprecated`),
  language and repo URL. Names must be kebab-case; duplicates and bad
  entries are rejected with the field named. Lookup by owner or lifecycle.
- **Software templates** (`devex_portal/templates.py`) — scaffold a new
  service from `spring-boot-service`, `react-frontend` or `python-worker`.
  Missing required inputs are rejected by name; rendered file lists are
  returned as data, not written to disk.
- **Plugin registry** (`devex_portal/templates.py`) — register portal
  plugins with capabilities and a compatible portal-version range
  (inclusive semver compare), and list plugins by capability.
- **CI/CD quality gate** (`devex_portal/pipelines.py`) — a pipeline run
  records unit, integration and end-to-end counts plus coverage and open
  critical vulnerabilities. The gate fails the release when any test
  failed, coverage is under the 80% floor, or a critical vulnerability is
  open — and names every rule that failed.
- **SLO checks** (`devex_portal/slo.py`) — p95 latency and error rate
  checked against per-service targets, plus a load-test summary with an
  SLA verdict (throughput, p95, error percentage).
- **CLI** (`devex_portal/cli.py`) — `catalog-add`, `catalog-list`,
  `template-scaffold`, `plugin-register`, `gate-evaluate`, `slo-check`.
  JSON in, JSON out; exit 0 pass, 1 failed gate/SLO, 2 bad input.

## CrowdStrike update (Dec 9, 2026)

Updated for the CrowdStrike Experienced Platform Engineer role (Req
R30811): a new `devex_portal/golden_paths.py` module adds the paved-road
pieces that role asks for — reusable GitLab CI templates with
protected-branch deploy rules, Helm values validation (image tag,
replicas, resource requests/limits, service account), a supply-chain
security gate (build provenance with SLSA level, verified signatures,
secret detection, merge-request approval, protected branches),
observability-by-default wiring (Datadog monitors and dashboards,
PagerDuty routing, Grafana dashboards, OpenTelemetry traces and JSON
logs), and rollout-risk evaluation (canary size vs remaining error
budget, rollback plan required). `run_demo.py` now demonstrates the
golden paths, and `tests/test_golden_paths.py` adds 21 tests.

## Honest scope

This is a model of a portal's catalog, template, plugin, gate and SLO
logic, driven by seeded fixtures. It is NOT a Backstage installation, NOT
a real CI system, talks to no real Jenkins/GitHub/SonarQube, and runs no
real load test. Java/Spring Boot and React/TypeScript appear as template
definitions (file lists and required inputs), not as implemented services —
the implemented backend here is Python. The author's verified Java/Spring
Boot work lives in `spring-boot-rest-banking-api` in the same repo.

## Run it

```bash
pip install -r requirements.txt
python -m pytest tests -q
python run_demo.py
python -m devex_portal.cli catalog-list --file fixtures/catalog.json
python -m devex_portal.cli gate-evaluate --file fixtures/pipeline-run.json
python -m devex_portal.cli slo-check --p95-ms 180 --error-rate-pct 0.4
```

## Demo

`run_demo.py` registers the 3-service fixture catalog, scaffolds the
Spring Boot template, evaluates the fixture pipeline run (214 unit + 38
integration + 12 end-to-end tests passed, 87% coverage, 0 critical vulns
→ gate PASS), and checks SLOs (p95 180 ms vs 250 ms target, 0.4% errors
vs 1.0% target → PASS).

## Tests

77 pytest tests pass: catalog validation and lookup, template rendering
and input errors, plugin version ranges, gate rules (failed tests,
coverage floor, critical vulns, exact-boundary cases), SLO breaches,
CLI exit codes for pass, fail and bad input, plus 21 golden-path tests
(GitLab CI templates, Helm values, supply-chain gate, observability
defaults, rollout risk).
