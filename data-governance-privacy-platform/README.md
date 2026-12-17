# Data Governance & Privacy Platform

A local, end-to-end data-governance platform built in Python (standard
library only) — a portfolio project matching the charter of SoFi's
**Data Trust** organization and its "Senior Software Engineer, Data
Platform" role.

**All data is synthetic and seeded in code.** No real company or customer
data appears anywhere in this project, and nothing here was used in
production or by any real company.

## What it does

| Module | SoFi Data Trust charter item |
|---|---|
| `governance/catalog.py` | **Metadata architecture** — a registry of datasets with owner team, source system (Snowflake / S3 / Postgres), columns, retention window and legal-hold flag |
| `governance/classify.py` | **Data classification** — rule-based PII/sensitivity classifier (email, phone, SSN, person name, street address, account numbers, dates of birth) using column-name patterns plus sampled-value checks; every classification names the rule that fired |
| `governance/masking.py` | **Data masking for sensitive data in Snowflake** — redact, partial mask (last 4), deterministic SHA-256 hash, tokenize; restricted columns are never returned raw to non-privileged roles |
| `governance/access.py` | **Fine-grained least-privilege access (RBAC)** — roles (admin, data-engineer, analyst, auditor) plus purpose-based rules; includes an access-request log |
| `governance/retention.py` | **Data retention and legal-hold enforcement** — per-dataset actions (retain / delete-candidate / held); a legal hold blocks deletion entirely |
| `governance/erasure.py` | **CCPA/GDPR deletion and access automation** — erases a subject's records across all datasets, skips held datasets, and produces an audit report |
| `run_governance.py` | End-to-end demo + **affiliate boundary / GLBA-FCRA-style purpose controls** (e.g. support staff may not read restricted columns; model training is blocked on held data) and **pipeline observability** via the human- and machine-readable reports it writes |

The demo also seeds the catalog with realistic columns and a few planted
PII columns, so classification, access, retention and erasure all run
against the same data.

## Data Loss Prevention — inline inspection (added Dec 2026)

The platform also covers data **in motion**, not only data at rest:
`governance/dlp.py` scans request/response payloads in-line the way a
DLP product does — detect, classify and protect sensitive data before
it leaves the boundary. Added for a Cloudflare Systems Engineer, Data
Loss Prevention application (Greenhouse 8386246).

| Piece | What it does |
|---|---|
| `governance/dlp.py` | **Detection** — card numbers with a Luhn check, SSNs with an area-code validity check, secrets by known prefix (`sk-`, `AKIA`, `ghp_`, `xoxb-`) and by Shannon entropy of long tokens, health-record ids (MRN / patient id), trade-secret keywords, emails. Every finding names its detector, carries a confidence score (0–1) and masked evidence |
| `governance/dlp.py` | **Scoring** — payload score from the strongest finding, boosted when several independent detectors fire; labels clean / low / medium / high |
| `governance/dlp.py` | **Policy enforcement** — per-category actions (block payment cards, government ids and credentials; redact health records and contacts; quarantine trade secrets). A low-confidence hit is redacted, never blocked, so a weak signal cannot drop traffic on its own |
| `run_dlp.py` | End-to-end demo over 8 synthetic requests; writes `dlp_report.txt` and `dlp_report.json` with per-request verdicts and scan-latency stats |

## DLP demo results (real run)

8 synthetic requests inspected, **417 bytes scanned**, **8 findings**:
**3 blocked** (payment card, API key, SSN), **2 redacted** (health
record, contact email), **1 quarantined** (trade-secret document),
**2 allowed** (clean traffic). Average scan time **0.081 ms** per
request, max **0.227 ms** — the latency observability a DLP service
needs to prove it keeps up with line rate.

## How to run

```bash
pip install -r requirements.txt   # pytest only
python run_governance.py          # demo: writes governance_report.txt + governance_report.json
python run_dlp.py                 # DLP demo: writes dlp_report.txt + dlp_report.json
python run_lakehouse.py           # lakehouse demo: writes lakehouse_report.txt + lakehouse_report.json
python run_export.py              # export demo: writes export_report.txt + export_report.json
python run_workflow.py            # privacy-rights workflow demo: writes workflow_report.txt + workflow_report.json
python run_mdm.py                 # MDM demo: writes mdm_report.txt + mdm_report.json
python run_lineage.py             # lineage demo: writes lineage_report.txt + lineage_report.json
python run_observability.py       # observability demo: writes observability_report.txt + observability_report.json
python run_security_telemetry.py  # security-telemetry demo: writes security_telemetry_report.txt + security_telemetry_report.json
python -m pytest -q               # tests (run with PYTHONPATH=. so the governance package resolves)
```

Requires Python 3.12. The app code uses only the standard library, so it
runs anywhere with system Python.

## Demo results (real run)

Seeded catalog: **4 datasets** (`members`, `transactions`,
`loan_applications`, `support_tickets`) across Snowflake, Postgres and S3.

- **Classification:** 29 columns classified — 16 internal, 9 confidential,
  4 restricted. Planted PII found as expected: `ssn` and `account_number`
  restricted; `email`, `phone`, `full_name`, `date_of_birth`,
  `street_address`, `income`, `credit_score` confidential.
- **Access requests:** 8 evaluated — **4 allowed, 4 denied**.
  Denied: analyst reading `ssn` (restricted ceiling), model training on
  `loan_applications` (legal hold), support purpose reading
  `account_number` (purpose restriction), unknown role `intern`.
  Allowed: analyst reporting on `members`, auditor audit read (masked
  only), admin operations on `ssn`, analyst model training on
  `transactions`.
- **Retention:** `transactions` is a delete-candidate (age 800d >
  retention 730d); `loan_applications` is held (legal hold);
  `members` and `support_tickets` retained.
- **Erasure (CCPA/GDPR) for subject `SUBJ-1007`:** **4 records erased**
  (1 in `members`, 2 in `transactions`, 1 in `support_tickets`); the
  subject's 1 record in `loan_applications` was **kept under legal hold**
  and reported as held.
- **Tests:** **234 passed** (`PYTHONPATH=. python -m pytest -q`) — 209 prior tests plus 25 new security-telemetry tests — including a determinism test — running each demo twice produces byte-identical reports. (The workflow report carries a random export request id, so its JSON differs run to run; the workflow *results* are identical.)

## Subject access / export — GDPR & CCPA rights requests (added Dec 2026)

Built for Perplexity's **Member of Technical Staff (Software Engineer,
Privacy)** role: the export half of a privacy-rights request — access,
export, deletion and opt-out all run through the same catalog, so one
request type never drifts from the others.

| Piece | What it does |
|---|---|
| `governance/export.py` | **Subject access / export (GDPR Art. 15/20, CCPA access)** — gathers one subject's records across every dataset; the subject sees their own data in full, an auditor sees restricted columns hashed and confidential columns partially masked, privileged staff see full values, and an unknown role is rejected outright |
| `governance/export.py` | **Audit-ready record** — every export carries a request id plus the datasets searched, record totals and masked-field counts, so the request is provable after the fact |
| `governance/export.py` | **Legal holds respected, not bypassed** — a held dataset is included in the export and flagged `held: true`; a hold blocks deletion and model training, never a subject's right to see their own data |
| `run_export.py` | End-to-end demo for subject `SUBJ-1007`, exported twice (as the subject, as an auditor); writes `export_report.txt` and `export_report.json` |

## Export demo results (real run)

Subject `SUBJ-1007`: **5 records across 4 datasets** (`members` 1,
`transactions` 2, `loan_applications` 1, `support_tickets` 1).

- **As the subject:** 5 records, **0 fields masked** — a person sees
  their own data in full.
- **As an auditor:** the same 5 records, **14 fields masked** —
  `loan_applications` 5 (held, still exported and flagged),
  `members` 6, `transactions` 2, `support_tickets` 1.
- **Tests:** 8 export tests, including determinism — two auditor
  exports of the same subject produce identical output.

## Privacy-rights workflow — CCPA/GDPR requests, orchestrated (added Dec 2026)

Built for SoFi's **Software Engineer, Data Platform** role (Privacy
Engineering, Data Trust, Greenhouse 8223788003): the request
orchestration around the access/erasure modules — the JD's "services
supporting CCPA/GDPR access and deletion workflows", "tests,
monitoring, alerts, and operational documentation", and its
nice-to-haves (workflow orchestration, monitoring/observability).

| Piece | What it does |
|---|---|
| `governance/workflow.py` — `PrivacyRequest` / `WorkflowRunner` | **Request lifecycle** — received → identity-verified → in-progress → fulfilled, with `failed` (a step exhausted its retries) and `rejected` (identity not verified) as terminal states; **SLA deadlines** — CCPA 45 days, GDPR 30 days |
| `governance/workflow.py` — `run_step` | **Idempotency + retries** — each step runs under a `request_id:step_name` key; re-running a completed step returns its stored result, so a crashed workflow can never erase or export the same subject twice; a raising step is retried up to 3 times |
| `governance/workflow.py` — `fulfill` | **Fulfilment** — erasure through `process_erasure`, access through `process_export`; legal holds still block deletion, held datasets are exported and flagged |
| `governance/ops.py` | **Monitoring and alerts** — SLA breach is `critical`, ≤ 5 days left is a `warning`; a failed request is `critical`, a rejected one a `warning`; `health_summary` gives the on-call dashboard counts by state, overdue requests, and the alert list |
| `run_workflow.py` | End-to-end demo over 4 requests; writes `workflow_report.txt` and `workflow_report.json` |

## Workflow demo results (real run)

4 requests on day 28: **REQ-001** CCPA erasure fulfilled — **2 records
erased** (`members`, `support_tickets`), the subject's record in
`loan_applications` **kept under legal hold**; **REQ-002** GDPR access
fulfilled — **1 record exported** (only the held record remained after
the erasure); **REQ-003** CCPA erasure for an unknown subject —
**rejected**, identity not verified, nothing deleted; **REQ-004** GDPR
erasure left open — **2 days to its deadline**, firing the SLA
warning. A flaky downstream step failed twice and **recovered on
attempt 3 of 3**; re-running REQ-001's verify step returned the stored
result without re-executing. Health: **2 alerts, 0 critical,
2 warning**.

**Honest limits:** the runner is an in-process step executor, not
Airflow or Temporal — step order, retries, idempotency keys and the
audit trail are the tested logic. A production deployment would run
each step as a task in a real orchestrator with the same keys and
state machine, read from Snowflake / Postgres / S3 instead of the
in-memory catalog, and feed the alerts into the team's pager.

## Open lakehouse foundation — governed tables (added Dec 2026)

Built for Instacart's **Data Governance and Foundations** team
(Senior Software Engineer II, Data Infrastructure, Greenhouse
8444149): the same governance controls, now on the lakehouse table
layer — open formats, catalog and metadata services, and cost
accounting, the way the JD's stack (Iceberg, Delta Lake, Trino,
Spark, Kafka, Flink) is organized.

| Piece | What it does |
|---|---|
| `governance/lakehouse.py` — `LakehouseCatalog` / `LakehouseTable` | **Catalog and metadata services** — tables registered with format (Iceberg / Delta / Hudi), namespace, owner team, partition columns, retention, legal hold |
| `lakehouse.py` — snapshots | **Table formats and time travel** — append-only snapshots with parent lineage; `read_snapshot(id)` reads an earlier version of a table |
| `lakehouse.py` — `evolve_schema` | **Schema evolution** — add a column, or widen int → bigint / float → double; dropping or narrowing a column is rejected, so a change can never silently lose data |
| `lakehouse.py` — `GovernedScanner` | **Governance controls on every scan** — the same RBAC + purpose rules as the catalog (analysts cannot read restricted columns, auditors read masked only, model training is blocked on held tables); partition pruning counts files scanned vs skipped |
| `lakehouse.py` — `CostTracker` | **Cost efficiency** — per-engine USD per GiB scanned (Trino / Spark / Flink), totals by engine and by table |
| `lakehouse.py` — `compact` | **Storage layout** — tables with many small files are flagged and rewritten into fewer, larger files as a new snapshot, so lineage is kept |
| `run_lakehouse.py` | End-to-end demo over 3 synthetic tables; writes `lakehouse_report.txt` and `lakehouse_report.json` |

## Lakehouse demo results (real run)

3 tables: `orders` (Iceberg, 2 snapshots, `loyalty_tier` added by
schema evolution), `shopper_events` (Delta, 60 small files),
`payments` (Hudi, under legal hold). 6 governed scans:

- **Analyst, one partition of `orders`:** allowed — 1 file scanned,
  3 pruned, 6 rows, 0.0625 GiB, $0.0003.
- **Analyst asking for `payment_card` (restricted):** **denied** —
  role may not read restricted columns.
- **Auditor reading `customer_email`:** allowed **masked** — 20 rows,
  0.25 GiB, $0.0013.
- **Data-engineer reading `payments`:** allowed — 8 rows, 0.1875 GiB,
  $0.0008.
- **Model training on `payments`:** **denied** — table is under legal
  hold.
- **Streaming scan of `shopper_events` (Flink):** allowed — 120 rows,
  0.117188 GiB, $0.0007.
- **Time travel:** `orders` snapshot 1 still reads its 3 files.
- **Cost:** 0.617188 GiB scanned, **$0.0030 total** (Trino $0.001563,
  Spark $0.00075, Flink $0.000703); `orders` is the costliest table.
- **Compaction:** `shopper_events` flagged (60 files averaging
  2.0 MiB) and rewritten **60 files → 1 file**, rows preserved (120).

## AI governance — use-case intake, risk assessment, approval gate (added Dec 2026)

The same platform, extended to the AI-governance side of the charter:
every AI use case is registered, scored across responsible-AI
dimensions (fairness, transparency, explainability, accountability,
privacy, safety), mapped to the controls it needs, and gated — a use
case ships only when its required controls are in place.

| Piece | What it does |
|---|---|
| `governance/ai_governance.py` | **Use-case registry** — id, owner, domain, model type (generative / predictive / rules), source datasets from the catalog, personal-data and automated-decision flags, human-review flag |
| `governance/ai_governance.py` | **Risk scoring** — deterministic 0–3 score per dimension from the use-case facts; overall tier Low / Moderate / High / Critical from the highest dimension |
| `governance/ai_governance.py` | **Control mapping** — 10 controls, each labelled with its NIST AI Risk Management Framework function (GOVERN, MAP, MEASURE, MANAGE) and ISO/IEC 42001 clause, so the control set is traceable to the published frameworks |
| `governance/ai_governance.py` | **Approval gate** — APPROVED when all required controls are implemented, BLOCKED when a High/Critical use case is missing any, CONDITIONAL for Moderate tiers with gaps |
| `run_ai_governance.py` | Demo over 4 seeded use cases; writes `ai_governance_report.json` / `.txt` |

## AI governance demo results (real run)

- **UC-101** customer-support reply drafting (generative, external, personal data): **Critical, BLOCKED** — 6 required controls, 3 missing (AI disclosure, misuse review, personal-data masking).
- **UC-102** billing anomaly detection (predictive, automated decision, human review): **High, APPROVED** — 7 required controls, all implemented.
- **UC-103** outage triage classifier (no personal data, no automated decision): **Low, APPROVED** — 0 required controls.
- **UC-104** credit-limit decisions with no human review: **Critical, BLOCKED** — 9 required controls, 8 missing.

```bash
python3 run_ai_governance.py
python3 -m pytest tests/test_ai_governance.py -q   # 16 tests
```

## Data quality framework — rule sets, scoring, remediation, escalation (added Dec 2026)

The governance capability the platform was missing, built for an AI
governance engineering role: a rule-based framework that scores a
dataset across the six standard dimensions — accuracy, completeness,
timeliness, validity, consistency, uniqueness — and turns failures
into remediation tickets with an escalation model.

| Piece | What it does |
|---|---|
| `governance/quality.py` | **Rule sets** — one rule per dataset column: not-null (completeness), range / allowed-set (accuracy), regex (validity), freshness vs a reference time (timeliness), cross-column predicate (consistency), duplicate detection (uniqueness); each rule carries its own pass-rate threshold, severity and weight |
| `governance/quality.py` | **Scoring** — per-rule pass rate, per-dimension weighted score, overall weighted score; grades Pass ≥95%, Watch ≥80%, Fail below |
| `governance/quality.py` | **Remediation + escalation** — one ticket per failing rule, owned by the dataset's team; critical failures start at the steward, the rest at the data owner; breaching the severity SLA (minor 30d / major 14d / critical 3d) escalates data owner → steward → governance council |
| `run_quality.py` | Demo over 3 seeded datasets with planted defects; writes `quality_report.json` / `.txt` |

## Data quality demo results (real run)

- **customers** (6 rules, planted bad email, missing email, age 250, stale signup, duplicate id, cancelled legacy plan): overall **77.8% [Fail]** — validity 66.7%, uniqueness 66.7%; 6 remediation tickets, the 2 critical ones escalated to the governance council.
- **transactions** (4 rules, planted negative amount, stale row, EUR currency): overall **85.0% [Watch]** — 3 failing rules, 3 tickets.
- **meter_readings** (3 rules, planted negative kWh, stale reading, read date before previous read): overall **75.0% [Fail]** — 3 failing rules, 3 tickets.

```bash
python3 run_quality.py
python3 -m pytest tests/test_quality.py -q   # 20 tests
```

## MDM, lineage, observability — governance platform engineering (added Dec 2026)

Built for U.S. Bank's **Sr. Data Governance Platform Engineer** role (Req 2026-0032603, Cupertino): the three capabilities the JD names that the platform did not yet cover — scalable MDM solutions with match/merge rules and multi-system integration pipelines, end-to-end data lineage, and data observability across hybrid / multi-cloud environments.

| Piece | What it does |
|---|---|
| `governance/mdm.py` — `MDMEngine` / `SourceRecord` / `GoldenRecord` | **Master data management** — deterministic matching (exact SSN / account number / email, or fuzzy name + date of birth), transitive clustering, and merge into golden records with per-field survivorship (highest-priority source wins, ties to most recent) and provenance (which system and record supplied each value) |
| `governance/mdm.py` — conflicting-SSN guard | **No false merges** — two records with different SSNs never match, even when names and birth dates agree; the demo proves a same-name different-person record stays separate |
| `governance/mdm.py` — `GoldenRecord.view` | **PII on the golden record** — restricted fields (SSN) are hashed for non-privileged roles and shown raw only to privileged roles, using the platform's existing masking rules |
| `governance/lineage.py` — `LineageGraph` | **Data lineage** — dataset/column graph with transitive upstream/downstream tracing, shortest path, jobs on a path, and cycle detection |
| `governance/lineage.py` — `impact` | **Impact analysis** — changing a column lists every downstream node, dataset, and job, and flags restricted (PII) columns downstream so a steward reviews the change before it ships |
| `governance/observability.py` — `ObservabilityMonitor` | **Data observability** — per-dataset SLAs checked against pipeline runs: freshness vs SLA, row volume vs expected band, schema drift vs registered columns, and failed-run rate; a 0–100 health score and severity-ranked alerts (critical first) |
| `run_mdm.py` / `run_lineage.py` / `run_observability.py` | End-to-end demos over synthetic data; each writes its own `*_report.txt` and `*_report.json` |

## MDM / lineage / observability demo results (real run)

- **MDM:** 7 source records across Snowflake, S3, and Postgres → **4 golden records**; 3 records merged into 2 multi-source clusters. Person A merged from 3 systems (exact SSN + fuzzy name/DOB); Person D merged on account number; the same-name different-SSN record stayed separate. Survivorship picked the Snowflake phone over the newer S3 value (source priority beats recency). Analyst views of every SSN are hashed, never raw.
- **Lineage:** 14 nodes, 8 edges. `members.ssn` flows to `loan_applications.ssn` and `reporting_mart.ssn_hash`; impact analysis for changing `members.ssn` flags `loan_applications.ssn` as restricted downstream and requires steward review. No cycles.
- **Observability:** `members` health **100/100**; `transactions` health **35/100** — stale (29.5h vs 12h SLA, critical) and low volume (41,000 vs 80,000–120,000 expected); `loan_applications` health **65/100** — schema drift (added `employment_status`) plus 1 failed run of 2. **4 alerts** (1 critical, 3 warning).

```bash
python3 run_mdm.py
python3 run_lineage.py
python3 run_observability.py
python3 -m pytest tests/test_mdm.py tests/test_lineage.py tests/test_observability.py -q   # 44 tests
```

**Honest limits:** the MDM engine is an in-memory matcher, not a production MDM hub — match rules, survivorship, and provenance are the tested logic; a production deployment would run the same rules as Spark jobs over Databricks/Snowflake tables. The lineage graph is seeded in code, not harvested from a real catalog; the observability monitor reads run records passed in, not a live orchestrator or metrics store.

## Security telemetry — ingest, mask, detect, route (added Dec 2026)

Built for UnitedHealth Group / Optum's **Senior Data Engineer
(Security Data)** role (Req 2390610): the security-data side of the
platform — telemetry events from SIEM, identity and cloud-audit
sources are ingested, PII/PHI inside event payloads is masked before
storage, rule-based detections run over the masked stream, and alerts
are routed by severity, with events linked to MDM golden records so
an investigation starts from one trusted identity.

| Piece | What it does |
|---|---|
| `governance/security_telemetry.py` — `normalize_event` / `SecurityTelemetryPipeline.run` | **Ingest** — validates required fields (event id, timestamp, source, event type); malformed events are quarantined with a reason instead of silently dropped or loaded |
| `governance/security_telemetry.py` — `mask_event` | **PII/PHI masking in telemetry** — SSN, MRN, credentials are hashed for non-privileged roles and email/phone partially masked, reusing the platform's masking rules; privileged roles (admin, data-engineer) see raw values; the original event is never mutated |
| `governance/security_telemetry.py` — `detect_*` | **Detection** — brute force (6+ failed logins from one IP in 10 minutes), impossible travel (one user, two regions in 60 minutes), privilege escalation followed by bulk export within 30 minutes, off-hours bulk export (00:00–05:00); alerts are deduplicated by rule + subject and ranked critical → high → medium |
| `governance/security_telemetry.py` — `link_to_golden` | **MDM linkage** — an event is tied to the golden record of the person it concerns by email or SSN, so a security investigation starts from one trusted identity |
| `run_security_telemetry.py` | End-to-end demo over 15 synthetic events; writes `security_telemetry_report.txt` and `security_telemetry_report.json` |

## Security telemetry demo results (real run)

15 events received, **14 ingested, 1 quarantined** (truncated feed line,
no timestamp or event type). **12 PII/PHI fields masked** for the analyst
role — SSNs and MRNs hashed, never raw. **4 alerts** (2 critical, 1 high,
1 medium):

- **Brute force (critical):** 6 failed logins from 203.0.113.7 within 10 minutes.
- **Privilege escalation → bulk export (critical):** u-dana escalated privileges, then exported 120,000 rows within 12 minutes.
- **Impossible travel (high):** u-brian logged in from US-East, then EU-West, 20 minutes apart.
- **Off-hours export (medium):** bulk export at 02:30 by u-chen.

**8 events linked to MDM golden records** by email/SSN — including the
data-access event carrying Alicia Gomez's SSN, linked to her merged
golden record across Snowflake, S3 and Postgres.

```bash
python3 run_security_telemetry.py
PYTHONPATH=. python3 -m pytest tests/test_security_telemetry.py -q   # 25 tests
```

**Honest limits:** the detectors are deterministic rules over a
seeded batch, not a streaming SIEM — thresholds, windows and the
quarantine path are the tested logic; a production deployment would
run the same rules as a streaming job over Snowflake / Databricks
tables and S3 telemetry, with alerts feeding the team's on-call
routing instead of a text report. The masking reuses the platform's
rule-based masking, not a trained PII detector.

## Layout

```
governance/
  catalog.py     # dataset registry (metadata architecture)
  classify.py    # PII / sensitivity classification
  masking.py     # redact / partial / hash / tokenize
  access.py      # RBAC + purpose-based access, access-request log
  retention.py   # retention windows + legal holds
  erasure.py     # CCPA/GDPR subject erasure + audit report
  export.py      # GDPR/CCPA subject access/export + audit record
  workflow.py    # privacy-rights request lifecycle, retries, idempotency
  ops.py         # SLA monitoring, alerts, health summary
  dlp.py         # inline DLP: detection, scoring, policy enforcement
  lakehouse.py   # open lakehouse tables: snapshots, schema evolution,
                 # governed scans, cost tracking, compaction
  ai_governance.py  # AI use-case intake, risk scoring, NIST AI RMF /
                 # ISO/IEC 42001 control mapping, approval gate
  quality.py     # data-quality rule sets, six-dimension scoring,
                 # remediation tickets, escalation model
  mdm.py         # master data management: match/merge, survivorship,
                 # provenance, golden records
  lineage.py     # data lineage graph, tracing, impact analysis
  observability.py  # pipeline observability: freshness, volume,
                 # schema drift, health score, alerts
  security_telemetry.py  # security telemetry: ingest, PII/PHI masking,
                 # rule-based detection, MDM golden-record linkage
run_governance.py
run_dlp.py       # DLP demo over synthetic in-line traffic
run_lakehouse.py # lakehouse demo: governed scans, cost, compaction
run_export.py    # subject access/export demo for one subject, two roles
run_workflow.py  # privacy-rights workflow demo: 4 requests, SLA alerts
run_ai_governance.py  # AI governance demo: 4 use cases, risk tiers, gate
run_quality.py   # data-quality demo: 3 datasets, 13 rules, tickets
run_mdm.py       # MDM demo: 7 source records, 4 golden records
run_lineage.py   # lineage demo: members to reporting mart, impact analysis
run_observability.py  # observability demo: 3 datasets, health scores, alerts
run_security_telemetry.py  # security-telemetry demo: 15 events, 4 alerts, MDM links
tests/           # pytest suite (classify, masking, access, retention/erasure, export, demo, DLP, lakehouse, workflow, AI governance, data quality, MDM, lineage, observability, security telemetry)
governance_report.txt / .json   # generated by the demo run
dlp_report.txt / .json          # generated by the DLP demo run
lakehouse_report.txt / .json    # generated by the lakehouse demo run
export_report.txt / .json       # generated by the export demo run
workflow_report.txt / .json     # generated by the workflow demo run
ai_governance_report.txt / .json  # generated by the AI governance demo run
quality_report.txt / .json      # generated by the data-quality demo run
mdm_report.txt / .json          # generated by the MDM demo run
lineage_report.txt / .json      # generated by the lineage demo run
observability_report.txt / .json  # generated by the observability demo run
security_telemetry_report.txt / .json  # generated by the security-telemetry demo run
```

## Reporting-asset governance (added Dec 10, 2026)

`governance/reporting_governance.py` + `run_reporting_governance.py`,
added for a CVS Health Data Scientist, DI STARS Reporting Governance
application (R1107414). It consolidates a synthetic reporting-asset
inventory from Tableau, Power BI, Snowflake and Excel into one SQLite
governance repository: ownership/steward assignment, a certification
workflow (owner + steward required, retired assets barred, stale
certifications expire after 365 days), lifecycle tracking
(draft/active/deprecated/retired), an append-only history log, and a
governance dashboard summary (assets by platform/lifecycle, certified
share of active assets, unowned / uncertified / stale exception lists).
Demo result: 10 assets, 7 active, 4 certified active after the
stewardship fix-up pass, 1 stale certification expired. 9 new tests;
243 tests pass in the full suite. Honest limit: synthetic seeded data,
local SQLite — not Snowflake, and no Snowflake Cortex AI or
semantic-layer integration is claimed.

## Honest limits

- This runs locally with in-memory tables, not a Snowflake instance —
  the catalog, masking and erasure logic is the real deliverable; the
  storage layer is a simulation.
- The classifier is rule-based (name patterns + value regexes), not an
  ML model; a plain `YYYY-MM-DD` value is deliberately **not** treated
  as a date of birth, because transaction dates share that shape
  (see `test_plain_date_column_is_not_a_dob`).
- Erasure deletes rows from the in-memory tables; a production erasure
  would issue DELETEs against Snowflake / Postgres and object deletes
  in S3, then verify with a re-scan.
- The export reads the same in-memory tables and returns a JSON-able
  dict; a production export would stream the package from Snowflake /
  Postgres / S3 to the requester and store the audit record in an
  append-only log.
- The DLP detectors are pattern + entropy checks, not a trained ML
  model; a production DLP would add a trained document classifier and
  run the scanner as a distributed service at the edge, not in one
  Python process. Rust is the language the Cloudflare DLP product is
  written in; this project is Python, and Rust is not claimed anywhere
  in the resume.
- The lakehouse layer is in-memory table metadata, not a real Iceberg
  catalog, Parquet file, Trino cluster, or Spark job: snapshot lineage,
  schema-evolution rules, pruning arithmetic, and cost accounting are
  the tested logic, and no production Iceberg/Trino/Spark operation is
  claimed. The per-engine cost rates are illustrative platform rates,
  not Instacart's real prices.
- The MDM engine is an in-memory matcher, not a production MDM hub — match rules, survivorship with provenance, and PII masking on golden records are the tested logic; a production deployment would run the same rules as Spark jobs over Databricks / Snowflake tables, and no production MDM operation is claimed.
- The lineage graph is seeded in code, not harvested from a live catalog; the observability monitor reads run records passed in, not a live orchestrator or metrics store. Freshness, volume, schema-drift, and failure checks are the tested logic.
- The AI governance module is a rule-based model of the intake /
  scoring / gate workflow: the NIST AI RMF function and ISO/IEC 42001
  clause labels trace controls to the published frameworks, but this is
  not a certified management system, not production governance tooling,
  and not a claim of hands-on experience operating either framework in
  a job. Risk scores come from the use-case facts in code, not from a
  live model inventory.

## Web-analytics tagging validation (added Dec 2026)
`governance/tagging.py` models a synthetic tag plan (expected events per
page, required properties, consent-category gating, conversion-pixel
duplicate checks) and validates captured synthetic events against it,
reporting missing, unplanned, consent, property and duplicate-conversion
defects plus a KPI pass rate. No Adobe, Ensighten, OneTrust or other
vendor SDK is used; all data is synthetic.

## Purview-style sensitivity labeling + DLP policy (added Dec 2026)

Built for Microsoft's **Software Engineer, Security (Purview)** role
(Redmond, IC2): the discover → classify → label → protect loop at the
heart of Microsoft Purview, on synthetic documents only.

| Piece | What it does |
|---|---|
| `governance/purview.py` — `LabelStore.scan` | **Sensitive-data discovery + auto-labeling** — finds sensitive information types (credit card with Luhn check, SSN with area validity, credentials by prefix, email, phone; internal-only markings) and auto-applies a Purview-style sensitivity label: Public / General / Confidential / Highly Confidential. Evidence is masked, never raw; a scan only moves a label up |
| `governance/purview.py` — `set_label` | **Downgrade protection** — lowering a label requires a justification string and is written to the audit log, mirroring Purview's downgrade-justification control |
| `governance/purview.py` — `check_share` | **DLP policy check** — Highly Confidential external share/export is blocked; Confidential external share warns until justified; sensitive print is audited; every decision names the rule that fired and is audit-logged |
| `run_purview.py` | End-to-end demo over 6 synthetic documents; writes `purview_report.txt` and `purview_report.json` |

## Purview demo results (real run)

6 synthetic documents scanned and auto-labeled: **1 Public, 1 General,
1 Confidential, 3 Highly Confidential** (credit card, SSN, credential
found). 6 DLP checks: external share and export of Highly Confidential
**blocked**, Confidential external share **warned**, Confidential print
**audited**, Public external share and Highly Confidential internal
share **allowed**.

**Tests:** **265 passed** (`PYTHONPATH=. python -m pytest -q`) — 248
prior tests plus 17 new Purview labeling/DLP tests.
