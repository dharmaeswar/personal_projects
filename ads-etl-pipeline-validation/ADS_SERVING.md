# Ad creation and serving flows

Added Nov 30, 2026 for the Reddit Software Engineer, Ads role
(Greenhouse 8415553). The posting's backend is ad creation and
serving: own the APIs, schema design, data models and storage layers
behind reliable ad delivery; design for new formats and
experimentation; own reliability through observability, incident
debugging, test coverage and on-call. This module models that backend
in the same plain-Python style as the rest of the project.

## What it does

- **Creation** (`create_ad`) — validates a new ad (positive bid and
  daily budget, known format, unique id) and stores it active with
  zero spend. Bad values are rejected before anything is stored.
- **Serving** (`serve_ad`) — picks the best eligible ad for a request:
  active, targeting matches, daily budget not spent. Ranking is by
  bid. Every serve records an impression event, so delivery is
  traceable end to end.
- **Experimentation** (`assign_variant`) — deterministic variant
  assignment from a hash of experiment + user id, so the same user
  always lands in the same arm.
- **Events** (`record_event`) — impression/click validation. A click is
  rejected when it has no matching impression, so clicks can never
  exceed impressions; a click books its CPC onto the ad's spend, which
  is what enforces the daily budget in serving.
- **Dashboards** (`build_dashboard`) — per campaign/format rollup:
  impressions, clicks, CTR, spend (clicks x CPC).
- **Observability** (`metrics_summary`, `debug_ad`, `runbook_lines`)
  — serving health (served, no-fill rate, CTR), the full event trace
  for one ad id, and a five-step on-call checklist.

## Run

```bash
python -m pytest tests/test_ad_serving.py -q   # 19 passed
```

## Honest limits

In-memory model, standard library only — not a production ad server.
There is no Go, Scala or Thrift here: those are JD skills Dharma has
not used, so they are NOT claimed on the resume and stay flagged as
gaps in the application package's NOTES.md. The API layer is
plain-Python request/response handlers (dicts in, dicts out), not an
HTTP server; the serving, ranking, budget and experiment logic is what
it demonstrates.
