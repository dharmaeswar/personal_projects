# Feature Delivery Platform

An end-to-end feature-delivery platform for a Senior Software Engineer — the
kind of tooling that carries a medium-complexity feature from technical
design through completion, with the release gate deciding whether it ships.

Built for the Marathon Petroleum Senior Software Engineer posting
(00025605): lead features end-to-end, design for automated testability,
run the DevSecOps release process, champion AI-assisted engineering, and
verify AI-generated code before it ships.

**All data is synthetic and local.** No model is called, no live service is
touched, and nothing here claims to be a production system — the checks are
deterministic rules over the feature itself, so a human reviewer can trust
the verdict.

## What it does

- **Design specs** (`feature_delivery/design.py`) — a feature's technical
  design with requirements traced to acceptance criteria, architecture fit,
  and an effort estimate. Validation flags untraced requirements, orphan
  criteria, missing architecture notes, and missing estimates; a spec can
  only be approved when validation is clean.
- **Automated testability** (`feature_delivery/testability.py`) — scores a
  feature's test plan 0–100 against coverage targets (unit 80%,
  integration 60%, e2e 30%), determinism rules (no wall-clock reads, no
  unseeded randomness, no live network), and mocked external dependencies.
- **AI-generated code verification** (`feature_delivery/ai_verification.py`)
  — reviews generated code on the JD's seven checks: provenance (model and
  prompt hash recorded), licensing (allowlist), correctness (tests pass),
  maintainability (file-size cap), security (unsafe calls, hard-coded
  secrets incl. AWS keys), test adequacy (80% coverage), and architectural
  fit (target layer must be allowed).
- **Feature lifecycle** (`feature_delivery/lifecycle.py`) — a state machine
  (draft → design → build → test → review → released) that rejects skipped
  stages and records history; tracks estimate vs actual days.
- **Release gate** (`feature_delivery/release.py`) — one verdict (ALLOW or
  BLOCK) from design approval, testability score, AI verification, docs,
  and reviewer approvals. BLOCK names every open item.

## Demo

```bash
pip install -r requirements.txt   # pytest only
python run_demo.py
python -m pytest -q               # 33 tests
```

Demo output: feature F-101 (quote totals) reaches review with design
coverage 100%, testability score 100/100, and release verdict ALLOW;
feature F-102 (bulk invoice export) blocks on missing architecture notes,
an untraced requirement, low coverage, nondeterministic tests, an unmocked
dependency, unrecorded AI provenance, an unlisted license, failed tests,
an unsafe call, a wrong layer, missing docs, and no approvals.
