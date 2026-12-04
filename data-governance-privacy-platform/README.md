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
python -m pytest -q               # tests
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
- **Tests:** **99 passed** (`python -m pytest -q`) — 48 governance
  tests plus 30 DLP tests plus 21 lakehouse tests — including a
  determinism test — running each demo twice produces byte-identical
  reports.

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

## Layout

```
governance/
  catalog.py     # dataset registry (metadata architecture)
  classify.py    # PII / sensitivity classification
  masking.py     # redact / partial / hash / tokenize
  access.py      # RBAC + purpose-based access, access-request log
  retention.py   # retention windows + legal holds
  erasure.py     # CCPA/GDPR subject erasure + audit report
  dlp.py         # inline DLP: detection, scoring, policy enforcement
  lakehouse.py   # open lakehouse tables: snapshots, schema evolution,
                 # governed scans, cost tracking, compaction
run_governance.py
run_dlp.py       # DLP demo over synthetic in-line traffic
run_lakehouse.py # lakehouse demo: governed scans, cost, compaction
tests/           # pytest suite (classify, masking, access, retention/erasure, demo, DLP, lakehouse)
governance_report.txt / .json   # generated by the demo run
dlp_report.txt / .json          # generated by the DLP demo run
lakehouse_report.txt / .json    # generated by the lakehouse demo run
```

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
