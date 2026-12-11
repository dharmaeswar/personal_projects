# PyTest API Automation Framework

A small, reusable REST API test framework in Python:

- Session-scoped fixture boots the system under test (a stdlib sample API) once per run.
- Tests cover health, list/get endpoints, JSON schema shape, data invariants, and 404 handling.
- High-volume data tests (`tests/test_volume_api.py`): the sample API serves 5,000 deterministic trade
  records through a paged `/trades` endpoint; tests page the whole dataset with no overlap or loss,
  check per-record invariants (positive price, quantity bounds, valid side/symbol, increasing timestamps),
  reject bad paging with 400, and hold a 1,000-row page inside a 2-second latency budget.
- Contract / schema checks (`qaops/contracts.py`, `tests/test_contracts.py`): a stdlib-only JSON
  contract validator (types, required keys, ranges, enums, regex, nested objects and arrays) applied
  to live plan and trade payloads, so a schema break fails as a readable violation list, not an error.
- Plain `urllib` client keeps dependencies to PyTest only; the client layer can be swapped for `requests` or a service-specific SDK without changing test intent.
- Layout mirrors production SDET practice: SUT in `sample_api/`, tests in `tests/`, shared setup in `conftest.py`.

## QA/DevOps release gate (`qaops/` + `run_gate.py`)

The framework also ships the release-gate tooling a QA/DevOps engineer runs before a business-systems
release is promoted:

- `qaops/health.py` — environment health checks: probe HTTP endpoints for expected status, latency
  budget and required JSON keys, plus a required-config check. Each check returns a structured result.
- `qaops/gate.py` — release-gate decision from a pytest summary: no failures or errors, pass rate at
  or above the minimum (default 1.0), and every required check passed. Report is JSON for CI.
- `run_gate.py` — runs the health checks, then the suite, then prints the gate report. Exit 0 on PASS.

- `qaops/contracts.py` — JSON contract validation for API responses: declare the expected shape
  (types, required keys, numeric ranges, enums, patterns, nested objects/arrays) and get back a list
  of violations; empty means the payload satisfies the contract.
- `qaops/install_kit.py` — installation-kit verification (`tests/test_install_kit.py`): a kit is a
  directory plus a JSON manifest of version and per-file SHA-256 checksums; `verify_kit` reports a
  missing directory, a bad version, a missing or tampered file, or an unexpected extra file as a
  readable violation list, and `build_manifest` builds the manifest a kit ships with.
- `sample_api/server.py` — also serves `/trades`: 5,000 deterministic trade records, paged with
  `?limit=&offset=`, plus `/trades/<id>`.

```bash
PYTHONPATH=. pytest -q          # 78 tests: API suite + volume + contract + qaops + ai_testing + install kit + BDD + synthetic
python3 run_gate.py             # health checks + suite + JSON gate report, exit 0 on PASS
```

## AI-driven testing (`ai_testing/` + `tests/test_ai_testing.py`)

Deterministic, stdlib-only helpers that mirror AI-assisted SDET workflows — no model call, each with tests and a plain-text report for CI:

- `ai_testing/self_healing.py` — self-healing locators: an ordered fallback chain (id, then CSS, then text) so a renamed element heals instead of failing, and the healing is logged; a `StubDriver` stands in for a real Selenium WebDriver in tests (plug a real driver in with a one-method adapter). `find_with_timeout` retries the chain while an element loads late.
- `ai_testing/anomaly.py` — predictive insights from run history: flags flaky tests (mixed pass/fail), duration drift (recent mean 1.5x the earlier mean), and predicted failures (failure rate ≥ 0.5 over the last 3 runs).
- `ai_testing/generator.py` — automated test generation: turns a JSON API spec (endpoints, expected status, keys, response contract) into runnable pytest source, so new endpoints get status, key and contract coverage without hand-written boilerplate.

## Run

```bash
pip install pytest
PYTHONPATH=. pytest -q
```

## BDD scenarios, grouped suites, JUnit reporting (`qaops/bdd.py`)

A stdlib-only quality-engineering layer in the shape of a CI QA stack —
Cucumber-style feature files, TestNG-style tag groups, and the JUnit XML
report Jenkins publishes. It is **not** Cucumber, TestNG, Selenium, or
Playwright, and claims none of them: it parses Gherkin-like text
(`Feature` / `Scenario` / `Given` / `When` / `Then`, with `And`/`But`
inheriting the previous keyword and `@tag` lines per scenario), maps each
step to a Python callable by regex, filters scenarios by include/exclude
tags (the group mechanism), retries flaky scenarios while keeping the
attempt count visible, reports unmatched steps as `undefined` instead of
passing them, and renders `junit_xml()` plus a `summarize()` gate dict a
pipeline step can enforce. Browser steps plug in as ordinary callables, so
a real WebDriver/Playwright step definition replaces a stub without
changing feature files or reporting. Covered by `tests/test_bdd.py`
(13 tests); full suite is 78 tests.

## Synthetic test data & self-service provisioning (`qaops/synthetic.py`)

Updated Dec 11, 2026 for the Visa SW Engineer role (REF089459W, Platform
Engineering / Resolve Online): integration and regression suites across
interconnected systems need realistic, safe test data on demand.

- `generate(seed, n_accounts, txns_per_account, dispute_rate)` — deterministic
  synthetic accounts, transactions, and dispute cases; same seed, same set,
  so a failing regression run reproduces exactly. Holder/merchant values are
  synthetic references, never real names, card numbers, or emails.
- `validate(dataset)` — unique ids, referential integrity (case -> transaction
  -> account), currency/amount/status rules, and a scan rejecting
  card-number- or email-shaped values; violations are plain-language strings.
- `provision(seed, ...)` — generate + validate + a manifest (seed, id prefix
  for teardown, counts, SHA-256 of the canonical dataset) a self-service test
  environment can load and verify. Disputes are only raised on cleared
  transactions. 8 tests in `tests/test_synthetic.py`; full suite 78 tests.
