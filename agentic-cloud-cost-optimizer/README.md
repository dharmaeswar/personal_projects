# Agentic Cloud Cost Optimizer

An agentic AI service that watches cloud spend and turns it into prioritised,
priced optimisation work — built as the role project for the **Comcast —
Agentic/AI Software Engineer, FreeWheel (SEAM), R443638** application: audience,
identity, and measurement services where engineering performance has to connect
to financial outcomes (cloud spend, cost per transaction/activation, capacity,
reliability).

**All data is synthetic and seeded. No real AWS calls, no real model calls, no
credentials.** The agent's tools are deterministic local functions and the
retriever is token-overlap over a small runbook corpus, so every run is
reproducible offline; a real billing export, telemetry stream, or model client
plugs into the same interfaces.

## The problem

Cloud spend drifts in ways a monthly invoice cannot explain: one service spikes
after a deploy, one resource idles for weeks, and part of the bill arrives
untagged so nobody can charge it back. This service closes that loop: validated
billing + telemetry ingest, anomaly detection, utilisation scans, chargeback
allocation, forecasting, and an agent that plans the fix list with estimated
savings and a runbook for each item.

## What it does

- **Validated billing ingest** (`cost_optimizer/billing.py`) — schema checks on
  service, date, resource, team, and cost; bad rows are quarantined with the
  exact reason, never silently dropped; batches whose quarantine rate crosses
  5% are flagged. Daily totals per service, total cost.
- **Telemetry** (`cost_optimizer/telemetry.py`) — utilisation samples with
  range checks; per-resource average CPU/memory; underutilised resources
  (avg CPU < 20% and memory < 30% over at least 3 samples); cost per
  transaction / activation.
- **Anomaly detection** (`cost_optimizer/anomaly.py`) — rolling 7-day median
  baseline with a MAD spread; a day is flagged when spend exceeds the baseline
  by more than `max(3 * 1.4826 * MAD, 50% of baseline)`, with severity by ratio.
- **Chargeback** (`cost_optimizer/chargeback.py`) — requires team, cost-center,
  and environment tags; allocates spend by team and reports untagged spend and
  its share instead of silently assigning it.
- **Forecasting** (`cost_optimizer/forecast.py`) — least-squares trend on daily
  totals, 30-day projection, monthly run rate, and a ±1.96σ residual band.
- **Runbook retrieval** (`cost_optimizer/runbooks.py`) — deterministic
  token-overlap retrieval over six cost-optimisation runbooks (rightsizing,
  idle resources, spike investigation, storage tiering, commitments, tagging),
  length-penalised so a short on-topic runbook outranks a long loose one.
  A stand-in for a RAG retriever: no model calls.
- **Agentic planner** (`cost_optimizer/agent.py`) — an MCP-style tool registry:
  tools are registered with required scopes, calls are deny-by-default, and
  every decision is written to an audit log. The planner runs ingest → anomaly
  scan → utilisation scan → chargeback → forecast → runbook retrieval and
  returns recommendations sorted by estimated monthly savings, each with
  evidence, a runbook, and a risk note. Savings assumptions are stated in the
  code (rightsizing recovers half a resource's window cost).
- **JSON API** (`cost_optimizer/api.py`) — stdlib `http.server` service:
  `POST /billing`, `POST /telemetry`, `GET /anomalies`, `GET /chargeback`,
  `GET /forecast`, `GET /recommendations`, `GET /health`.
- `run_demo.py` — 30 days of synthetic billing for three services (one spike,
  one idle resource, untagged rows, one quarantined negative-cost row).
- `Dockerfile` (python:3.12-slim) and `.github/workflows/ci.yml` (pytest + demo).

## Run it

```bash
python -m pytest -q
python run_demo.py
python -m cost_optimizer.api   # serves on http://127.0.0.1:8765
```

## Tests

**43 tests, all passing** — billing ingest/quarantine, telemetry validation and
utilisation, anomaly detection (flat / spike / medium / short series),
chargeback allocation and untagged share, forecasting (flat / rising /
too-short), runbook retrieval, the tool registry's scope enforcement and audit
log, the planner's findings, savings ordering, and budget-breach handling, plus
a live HTTP round-trip through the API (health, billing ingest, recommendations,
bad-body 400, unknown-route 404).

## Design notes

- Bad billing or telemetry rows are quarantined with reasons, and a high
  quarantine rate flags the batch — the same data-quality stance as model
  validation: never silently drop input you cannot explain.
- The anomaly floor (`50% of baseline`) stops a flat baseline from flagging a
  small absolute rise; the MAD term adapts the threshold when spend is noisy.
- Recommendations carry an exposure figure as well as a savings estimate:
  a spike is priced as exposure, not as savings, because the fix is an
  investigation, not a deletion.
