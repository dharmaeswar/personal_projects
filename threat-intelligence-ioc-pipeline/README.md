# Threat Intelligence IOC Pipeline

A portfolio project built for a Senior Software Engineer, Threat
Intelligence (Cloudforce One) role: a threat-intelligence data pipeline
that ingests multiple threat feeds, normalizes indicators of compromise
(IOCs), maps them to MITRE ATT&CK-style tactics, techniques and
procedures (TTPs), correlates sightings across feeds, and exposes the
result to analysts over a read-only REST API.

All data is synthetic and seeded. No real threat actor, victim,
infrastructure or indicator is described, and nothing here is a claim
about any real threat activity. The feed names, indicator values, actor
labels and campaign names are invented.

## What it does

- **Ingest** (`threat_intel/feeds.py`, `threat_intel/correlate.py`) — three
  synthetic feeds (open-source, commercial, internal honeypot) with 15
  records: IPv4, domain, URL, MD5 and SHA-256 indicators, each with a
  threat type, campaign label, TTPs and a feed confidence score.
- **Normalize** (`threat_intel/normalize.py`) — strict validation per IOC
  kind (IPv4 parsing, domain rules, URL scheme/host checks, hex-length
  checks for hashes). Invalid values are quarantined with a reason
  instead of being dropped silently: 1 record is quarantined.
- **Dedupe** (`threat_intel/normalize.py`, `threat_intel/store.py`) — a
  SHA-256 fingerprint of `kind:value` collapses repeat sightings: 14
  sightings become 10 unique indicators, keeping the earliest first-seen
  date and the highest confidence.
- **TTP mapping** (`threat_intel/ttp.py`) — each indicator links to
  MITRE ATT&CK-style technique IDs (for example T1071.001, T1566.002,
  T1105) with names, so an analyst can pivot from an indicator to the
  techniques it supports.
- **Correlate** (`threat_intel/correlate.py`) — corroboration boost: an
  indicator seen by a second independent feed gains +8 confidence
  (capped at 95). 4 indicators are corroborated; for example
  `185.220.101.47` rises from 78 to 86.
- **Store** (`threat_intel/store.py`) — SQLite with a PostgreSQL-style
  relational schema: `indicators`, `sightings`, `indicator_ttps`,
  `campaigns` (via grouping) and `quarantine`. Plain portable SQL.
- **API** (`threat_intel/api.py`) — a read-only REST API on the standard
  library only: `GET /health`, `GET /indicators` (filters: `kind`,
  `min_confidence`, `campaign`), `GET /indicators/<fingerprint>`,
  `GET /campaigns`, `GET /ttps` (technique roll-up: indicator count, max
  confidence, campaigns per TTP). Bad filters return 400, unknown paths 404.
- **Report** (`threat_intel/report.py`) — an analyst summary: campaign
  roll-up, high-confidence indicators (>= 70) and the quarantine list,
  as text or JSON.
- **AI emulation layer** (`threat_intel/emulation.py`, added Dec 9,
  2026 for an AI Systems Engineer role) — SafeMind-style AI Security
  Factory shape over the same seeded intel: a deterministic retrieval
  index (`RetrievalIndex`, hashed token vectors standing in for
  embeddings) retrieves the top-k indicators per campaign; the
  retrieved TTPs are chained into multi-stage attack scenarios ordered
  by ATT&CK tactic; `coverage_report` measures MITRE ATT&CK coverage
  against seeded detection content (7/8 techniques covered, T1573.002
  a gap); `evaluate_scenario` scores groundedness and detection
  coverage per scenario; `OperatorFeedback` records red-team
  approve/reject decisions with tradecraft notes and re-ranks
  scenarios (rejected last); `EmulationMetrics` tracks retrieval
  latency, coverage and groundedness with fixed SLO checks. Run it
  with `python run_emulation.py` (or `--json`, `--campaign NAME`).

## Run it

```bash
python run_pipeline.py            # ingest, correlate, print the summary
python run_pipeline.py --json     # same, as JSON
python run_pipeline.py --serve --port 8080   # also start the REST API
python run_emulation.py           # RAG-grounded emulation scenarios + coverage report
```

## Tests

```bash
pip install pytest
python -m pytest -q
```

42 tests: IOC validation/normalization, full-pipeline counts, dedupe and
corroboration boosts, quarantine handling, store filters, campaign and TTP
rollups, report output, and live API calls (health, list, filters,
single-indicator lookup, 400/404 cases). 20 emulation tests: deterministic
retrieval and ranking, tactic-ordered chains, per-campaign scenarios,
coverage gaps, scenario evaluation, operator feedback re-ranking, SLO
checks, and an end-to-end run. **62 pytest tests, all passing.**

## Emulation results (seeded, reproducible)

- Scenarios: **2** (one per campaign), **11 stages** total, retrieval
  **1.04ms**.
- TTP coverage: **7/8 (87.5%)** — gap: T1573.002 (Encrypted Channel:
  Asymmetric Cryptography) has no seeded detection content.
- Scenario evals: aurora groundedness 1.0, detection coverage 1.0,
  score 1.0; boreal groundedness 1.0, detection coverage 0.8, score 0.9.
- SLOs met (retrieval under 500ms, mean groundedness 1.0).

## Honest limits

Everything is synthetic and in-memory by default: the feeds are invented,
there is no real Kafka stream, no real PostgreSQL server, no Go or
TypeScript code, and the API is a single-process standard-library server,
not a distributed service. It demonstrates the pipeline design —
ingestion, normalization, TTP mapping, correlation and analyst-facing
exposure — not production operation of it. The emulation layer calls no
real LLM and uses no real embedding model: retrieval is a deterministic
hashed token-vector stand-in, the detection-content map is invented demo
content (not any vendor's real coverage), and the scenarios model the
emulation shape — retrieval, chaining, coverage, evaluation, operator
feedback — not a production AI Security Factory.
