# Enterprise Observability & Event Management

A portfolio project for the **Ameriprise — Senior Observability Engineer**
application (Req R26_4616-1, Remote / Minneapolis MN). It builds the
observability and Event Management pipeline the role describes: metrics,
logs, traces and events from a microservice fleet, governed through
dedup, suppression, correlation, SLI/SLO error budgets, AIOps anomaly
detection, and high-confidence auto-remediation.

**All data is synthetic and seeded.** No real company, service, or
production incident is described. Dynatrace and ServiceNow are named
only as the integration points the role works with — this project models
their *behaviour* (APM-style telemetry, Event Management / CMDB
correlation) in plain Python, with no vendor API called.

## Problem statement

An enterprise fleet emits far more alerts than anyone can act on: the
same breach re-fires every minute, one failing service drags its
dependents into the alert stream, and flapping warnings bury the real
signal. The pipeline must turn that raw stream into a small number of
actionable incidents, prove the improvement with measured noise
reduction, track reliability against SLOs, and let automation act only
when confidence is high.

## What it does

- **Ingest** (`observability/events.py`) — seeded synthetic telemetry
  for six services (gateway, auth-service, checkout-api, payments-api,
  search-api, inventory-db): per-minute latency and CPU metrics, alert
  events when thresholds trip, and downstream error alerts. Two incident
  patterns are planted: a payments-api latency spike (minutes 120–149)
  and an auth-service CPU spike (minutes 180–199), plus duplicate
  re-fires and flapping connection-pool warnings as noise.
- **Topology / CMDB** (`observability/topology.py`) — each service has
  an owner team, a tier, and dependencies; `blast_radius` and
  `dependents` walk the graph so correlation and impact determination
  use configuration data, not event text.
- **Event Management governance** (`observability/processing.py`) —
  fingerprint dedup inside a 10-minute window, suppression of known
  flapping noise, correlation of related alerts into one incident using
  the service topology, and a noise report (noise reduction,
  actionable-alert rate, correlation effectiveness).
- **SLO / error budgets** (`observability/slo.py`) — per-service
  availability against a 99.9% SLO target, error-budget remaining, and
  30-minute burn rate.
- **AIOps anomaly detection** (`observability/aiops.py`) — rolling
  z-score (20-sample window, 3.0 threshold) over each service's latency
  series. Honest scope: a 3-sigma threshold also flags a few borderline
  points on normal noise; the planted spike dominates at z = 117.3.
- **Auto-remediation** (`observability/remediation.py`) — fires a
  playbook action (restart, scale, failover) only for high-confidence
  incidents (CRITICAL across multiple services, or |z| >= 5); every
  skip records its reason.

## Measured results (seed 42, 240 minutes)

- 3,064 events ingested; 184 raw alerts reduced to 11 actionable alerts — **94.0% noise reduction**.
- 4 incidents correlated from the alert stream; 25.0% multi-service correlation.
- 19 anomalies detected; the payments-api spike flagged at z = 117.3 in its first minute.
- 3 auto-remediation actions fired (restart payments-api, scale checkout-api); low-confidence incidents skipped with reasons logged.
- SLO: payments-api 99.17% availability vs 99.9% target (error budget exhausted); checkout-api 99.58% (budget exhausted); all other services 100.0%.

## Update — Ally Sr. Site Reliability Engineer (Dec 8, 2026)

Extended for the **Ally — Sr. Site Reliability Engineer** application
(Req R2601116, Detroit MI / Remote): the JD adds capacity planning,
incident response with post-mortems, and Prometheus/Grafana-style
observability to the same SLI/SLO core, so three modules were added:

- **Capacity planning** (`observability/capacity.py`) — least-squares
  trend on a daily utilization series, forecasting days to the 85%
  saturation threshold with a scaling recommendation. A one-window
  synthetic series cannot prove a trend, and the code says so.
- **Incident post-mortems** (`observability/postmortem.py`) —
  blameless post-mortem records: timeline, duration, contributing
  factors, action items with owners, and a recurrence check against
  earlier incidents sharing the same failure fingerprint.
- **Prometheus exposition** (`observability/prometheus.py`) — renders
  the SLO, burn-rate and capacity numbers as Prometheus text-format
  exposition (HELP / TYPE / gauge) that a Grafana dashboard could
  chart. Local formatter only: no Prometheus server is scraped and
  no Grafana instance is called.

## Run it

```bash
python3 -m pytest tests/ -q       # 64 tests
python3 run_demo.py               # end-to-end demo; writes observability_report.json
```

## Honest scope

This is a Python model of observability pipeline *design* (event
governance, correlation, SLO math, anomaly detection, remediation
policy). It is not Dynatrace, not ServiceNow, and not a production
monitoring deployment: no vendor integration is implemented, and
Dynatrace / ServiceNow Event Management / CMDB depth is a stated gap
on the author's record, not a claim made here.

## Update — Home Depot Software Engineer 2 (Dec 10, 2026)

Extended for the **Home Depot — Software Engineer 2 (Remote)** application
(Req195675): the JD centres on dashboards, logging, alerting and proactive
production responses with Grafana / Prometheus named in the stack, so one
module was added:

- **Grafana + alert rules** (`observability/grafana.py`) — generates an
  importable Grafana dashboard JSON (availability, error-budget, burn-rate,
  headroom and days-to-saturation panels, PromQL targets scoped per
  service) and Prometheus multi-window burn-rate alert rules (fast burn
  pages, slow burn tickets, exhausted budget pages), each with a runbook
  annotation. A validator rejects dashboards referencing metrics this
  project does not export. Generator only: no Grafana or Prometheus server
  is contacted and no production dashboard is claimed.

Test suite: 50 tests (`PYTHONPATH=. pytest tests/ -q`).

## Update — Tier 2 operational support triage (Dec 10, 2026)

Extended for a **UnitedHealth Group / Optum — Software Engineer
(Operational / Support / Implementation Specialist)** application
(board ID 104190951376, US remote): Tier 2 customer incident tickets on
identity and health platforms, system-health monitoring, war rooms,
scheduled on-call, and AI agents in operational workflows. One module
was added:

- **Tier 2 triage** (`observability/triage.py`) — generic structured-log
  search (service / level / text / time-window filters) and error-rate
  calculation over synthetic logs; ticket severity classification
  (SEV1–SEV4) from users affected plus live error rate, with SLA
  targets; war-room opening rules (SEV1/SEV2, or SEV3 on an identity
  service) with a ticket timeline; a seven-day 09:00–21:00 CT on-call
  roster; and a deterministic AI triage-summary draft that cannot be
  sent until a named human reviewer approves it.

Honest scope: this models the support *workflow* only. It is not
Datadog, Kibana, or Splunk, calls no vendor API, and claims no
production experience with those monitoring tools — that is a stated
gap on the author's record.

Test suite: 56 tests (`PYTHONPATH=. pytest tests/ -q`).

## Update — Microsoft Site Reliability Engineer IC2 (Dec 10, 2026)

Extended for the **Microsoft — Site Reliability Engineer, IC2** application
(job 200070019, Redmond WA, Cloud Operations & Innovation): internal
platforms for infrastructure, network, security and operations teams,
contributing to inventory and IP address management, monitoring pipelines,
operational reporting, and validation of integrated infrastructure data.
One module was added:

- **Infra inventory / IPAM / telemetry data quality**
  (`observability/infra_inventory.py`) — subnet allocation with overlap
  rejection, free-block search and utilization reporting; inventory
  reconciliation (missing / unexpected / stale / mismatched assets);
  telemetry validation over network, security, datacenter and infra
  sources (stale series, missing sources, minute gaps, invalid negative
  counts); recurring health-check failure detection and per-check pass
  rates for operational dashboards and runbooks.

Honest scope: CIDR arithmetic and synthetic-record checks in plain Python.
Not a production IPAM product, calls no vendor API, and describes no real
datacenter, network or security data. No PowerShell or Windows
administration is claimed — those remain gaps on the author's record.

Test suite: 64 tests (`PYTHONPATH=. pytest tests/ -q`).

## Update — Application Support Engineer, multi-tier RCA (Dec 14, 2026)

Extended for an **Application Support Engineer** style role (multi-tier
applications and APIs, observability tooling, CI/CD and DevOps,
AI-assisted log/telemetry root-cause analysis): one module was added:

- **Multi-tier application-support RCA**
  (`observability/app_support_rca.py`) — seeded synthetic logs for a
  web / API / database application where the database tier fails first
  (connection-pool exhaustion at minute 100), the API tier times out
  from minute 103 and the web tier returns upstream 503s from minute
  105, so the loudest tier is not the root cause. Records correlate by
  trace id across tiers; per-tier error rates compare the incident
  window against a 60-minute baseline; candidate causes are ranked by
  first-failure order, error-rate lift and downstream tiers degraded,
  each with its measured evidence attached. A deterministic AI-style
  RCA draft states a suspected tier, a confidence level from the score
  margin, and recommended checks — and cannot become an incident-ticket
  draft until a named human reviewer approves it. A healthy window
  yields a low-confidence draft rather than an invented cause.

Honest scope: plain Python over synthetic logs. This is not Dynatrace,
Splunk, Grafana, Azure Application Insights or ServiceNow, calls no
vendor API, and claims no production application-support, on-call or
healthcare experience — those remain stated gaps on the author's
record. The ticket draft mirrors common ITSM field shapes only and is
never filed anywhere.

Test suite: 71 tests (`PYTHONPATH=. pytest tests/ -q`), including 7
new tests in `tests/test_app_support_rca.py`.

## Business systems support update (Dec 14, 2026 — UHG Associate Business Systems Analyst, 104609320672)

`observability/business_systems_support.py` models enterprise non-clinical
business-application support: translating a business requirement into a
technical specification with acceptance checks, L2/L3 ticket triage across
incident/problem/change/service-request kinds with SLA-breach priority,
UAT/release-readiness gating with named blockers, access-change approval
with segregation of duties and an audit record, recurring-root-cause
automation opportunities, and a support report. Honest scope: synthetic
local data only — no real UHG/Optum system, healthcare data, vendor tool,
or production support ownership is claimed. Covered by 10 tests in
`tests/test_business_systems_support.py`; full suite 81 passed.

## Update — Tier 2 AI-agent automated incident triage (Dec 20, 2026)

Extended for a **Software Engineer (application support)** style role
(identity and health-platform application support, monitoring platforms,
on-call coverage, war rooms, AI agents/tools for automated triage): one
module was added:

- **Tier 2 agent triage** (`observability/tier2_agent_triage.py`) —
  synthetic monitoring signals (generic metrics/logs/traces field
  shapes) are fingerprint-deduped across sources, classified SEV1–SEV4
  from users affected and error volume with first-response SLAs, routed
  to identity-support vs health-platform-support queues, matched to a
  runbook catalogue by error signature, and assembled into an agent
  plan: correlate → classify → route → runbook → war-room decision →
  on-call check (Mon–Sun 09:00–21:00 CT window; outside coverage the
  plan queues for the next covered window) → drafted incident note.
  State-changing steps (MFA failover, pool resize, war room) stay
  blocked until a named human approves the plan; unknown signatures
  escalate to Tier 3 instead of guessing. `triage_metrics` summarizes
  incidents, war rooms and gated steps for a support-ops report.

Honest scope: plain Python over synthetic signals. This is not Datadog,
Kibana or Splunk, calls no vendor API, and claims no production use of
those tools, no OHID/GovID/Mahix or other real healthcare-platform
experience, and no real on-call or war-room duty — those remain stated
gaps on the author's record. The agent is a deterministic rule-based
stand-in behind human approval gates.

Test suite: 89 tests (`PYTHONPATH=. pytest tests/ -q`), including 8
new tests in `tests/test_tier2_agent_triage.py`.
