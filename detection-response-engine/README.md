# Detection Response Engine

A detection-as-code engine for security telemetry, built as a portfolio
project for a Security Software Engineer, Detection & Response role
(detection engineering, telemetry pipelines, response tooling).

## What it does

1. **Ingest** (`detection_engine/telemetry.py`) — generates seeded,
   synthetic telemetry from four sources: identity logins / MFA,
   cloud audit events (AWS-style IAM), endpoint process events, and
   CI build-pipeline events. 48 events per run, including 7 planted
   attack patterns. All data is synthetic; no real users, hosts,
   credentials, or production systems are involved.
2. **Normalize** (`detection_engine/normalize.py`) — maps every event
   into one schema and stores it in SQLite. Rows missing a required
   field, with a bad timestamp, or with a duplicate event id go to a
   quarantine table with a reason instead of being dropped silently.
3. **Detect** (`detection_engine/rules.py`) — 7 rules, each stating
   what it covers and what it misses:
   - R-001 impossible travel (high)
   - R-002 failed-login burst, 5+ in 10 min (high)
   - R-003 privilege escalation via IAM, non-admin actor (critical)
   - R-004 login from a never-seen ASN (medium)
   - R-005 MFA fatigue, denied push then approved push (high)
   - R-006 download-and-execute process chain (high)
   - R-007 build secret / artifact access from an external IP (critical)
   
   Finding ids are deterministic (rule + actor + asset + hour bucket),
   so repeat runs dedupe to the same findings.
4. **Respond** (`detection_engine/respond.py`) — a response playbook
   with a safety split: low-risk reversible actions (revoke session
   credential, block indicator) run automatically; destructive actions
   (isolate host, disable account) are HELD for human approval and
   never execute without it. Every action is idempotent per finding.
5. **Investigate** (`detection_engine/investigate.py`) — SQL helpers a
   responder runs in a SIEM: events by actor, failed logins by IP,
   events in a time window, findings by rule, and a timeline around a
   finding.
6. **Emulate** (`detection_engine/emulation.py`) — adversary-emulation
   scenarios (credential stuffing, stolen-session privilege
   escalation, benign admin work, benign same-country travel) that
   state which rules should fire. A scenario that fires nothing it
   should have is reported as a gap, not a pass.

## How to run

```bash
pip install -r requirements.txt   # pytest only; everything else is stdlib
python -m pytest -q               # 27 tests
python run_detection.py           # writes detection_report.json + detection_results.db
```

## Results from a real run

- 48 events generated, 48 stored, 0 quarantined, 0 duplicates.
- 8 findings: R-001 x1, R-002 x1, R-003 x1, R-004 x2, R-005 x1, R-006 x1, R-007 x1.
- 12 response actions: 9 executed (revoke credential x6, block indicator
  x3), 3 held for approval (disable account x2, isolate host x1). The two
  medium R-004 findings get no auto-response by design.
- Emulation: all 4 scenarios pass; every rule fires at least once on the
  full dataset.

## Cloud segmentation module (added Dec 11, 2026)

`detection_engine/cloud_segmentation.py` models multi-cloud network
telemetry for a cloud-security / microsegmentation role: synthetic
flow records from AWS/Azure/GCP-style exports (12 flows) are evaluated
against a least-privilege segmentation policy (internet->web:443/80,
web->app:8080, app->data:5432). Rules: SEG-001 internet reaching a
sensitive port (SSH/RDP/PostgreSQL/MySQL/Redis/MongoDB) is critical;
SEG-002 any flow outside the policy, high when it skips a tier
(web->data), medium otherwise; SEG-003 egress over a byte limit;
SEG-004 flows with no attributing rule id (visibility gap). Findings
are deterministic and deduped by rule+flow, ranked critical-first,
each with a remediation recommendation; recommendations are deduped.
Real run on the sample set: 12 flows (AWS 5, Azure 4, GCP 3),
8 findings (2 critical, 2 high, 4 medium), 5 clean flows.
7 new tests in `tests/test_cloud_segmentation.py`; 27 tests pass total.
Honest limit: Python stdlib on synthetic flows — no Go, no cloud API,
no real telemetry, no Kubernetes deployment of this module.

## Honest limits

- Python standard library only; no Panther, SIEM, or cloud API is called
  and no real telemetry is read — events are synthetic fixtures.
- The ASN baseline is a fixed table, not learned from history; in
  production it would come from a rolling 30-day lookup. R-004 also
  has no baseline for first-seen actors, so their first login fires
  it — in production a new actor would get a baseline grace period;
  the benign-travel emulation scenario therefore uses an actor with
  a known baseline.
- Response actions are simulated records in SQLite: nothing here revokes
  a real credential or isolates a real host.
- Rules are hand-written predicates, not a rules engine with a DSL;
  the point is the detection logic, testing, and response safety, not
  rule-language parsing.
- The resume does NOT claim production detection-engineering, Panther,
  osquery, eBPF, Go, or Rust experience — those depths are project-level,
  and the gaps stay flagged in the application package NOTES.md.
