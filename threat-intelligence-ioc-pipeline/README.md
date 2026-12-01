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

## Run it

```bash
python run_pipeline.py            # ingest, correlate, print the summary
python run_pipeline.py --json     # same, as JSON
python run_pipeline.py --serve --port 8080   # also start the REST API
```

## Tests

```bash
pip install pytest
python -m pytest -q
```

42 tests: IOC validation/normalization, full-pipeline counts, dedupe and
corroboration boosts, quarantine handling, store filters, campaign and TTP
rollups, report output, and live API calls (health, list, filters,
single-indicator lookup, 400/404 cases).

## Honest limits

Everything is synthetic and in-memory by default: the feeds are invented,
there is no real Kafka stream, no real PostgreSQL server, no Go or
TypeScript code, and the API is a single-process standard-library server,
not a distributed service. It demonstrates the pipeline design —
ingestion, normalization, TTP mapping, correlation and analyst-facing
exposure — not production operation of it.
