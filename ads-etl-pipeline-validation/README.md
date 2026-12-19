# Advertising ETL Pipeline Validation

## Update Dec 19, 2026 — core advertising datasets (DEPO-style)

Added `ads_etl/core_datasets.py` for a Data Engineer I role building
core advertising datasets for product, sales and finance analytics:
a dimensional model (`dim_campaign` + `fact_daily_campaign_metrics` at
campaign-day grain, date-partitioned), data-quality gates for
completeness, grain uniqueness and metric anomalies (robust z-score
per campaign), a documented schema/metadata catalog for both tables,
and legacy-vs-modern output-parity validation before a warehouse
cutover. Synthetic seeded events, standard library only: no AWS
Glue/EMR job, Apache Iceberg table, Redshift cluster or real DSP data
is used or claimed — each step names the production step it mirrors.
7 new tests (`tests/test_core_datasets.py`); 250 tests pass in total.
Run: `python run_core_datasets.py`.

A portfolio project for a Data Engineer role in advertising technology
(AdTech). It builds a small
bronze → silver → gold pipeline over synthetic ad impression / click /
spend events and validates every layer the way a data-quality team
would: schema enforcement, completeness, uniqueness, ranges,
referential integrity, spend arithmetic, late-arriving data handling,
and reconciliation of gold aggregates back to silver.

**All data is synthetic and seeded.** No real advertiser, campaign, or
spend data is used, and nothing here is a claim about any real company.

## What it does

- **Streaming-style ingest** — an in-memory event consumer delivers
  bronze events in batches with offsets and commits, so an
  uncommitted batch is re-delivered (at-least-once delivery). No broker
  or streaming library is involved; the consumer models the
  produce / poll / commit pattern in plain Python.
- **Bronze** — raw ingest into SQLite, append-only in spirit. Nothing
  is cleaned here, so bad source rows are visible.
- **Silver** — cleaned, deduplicated, type-checked events. Bad rows are
  moved to a quarantine table with the reason they failed instead of
  being dropped silently. Late-arriving rows (dated before the
  2026-10-01 watermark) are valid data: they land in silver flagged
  `late_arriving = 1` and are counted, not quarantined.
- **Gold** — daily spend, impressions, and clicks by campaign and
  channel, built from silver with a real SQL `GROUP BY` query
  (`sqlite3`, standard library only).
- **Lineage** — every silver row maps to its bronze `event_id`, and
  every gold group lists the silver `event_id` values that fed it
  (see `lineage.json`).
- **Transaction log** — every table write appends a versioned entry to
  `ads_tables/pipeline_log.json` (version, operation, rows added,
  rows removed).
- **Monitoring** — per-stage row counts and timings, failure rate,
  late-arrival rate, and throughput, printed in the report.
- **Privacy-safe reporting** (`ads_etl/privacy.py`) — a minimum-cell-size
  gate on the campaign/channel rollup: a group fed by fewer than 5 silver
  events is suppressed from published aggregates and listed with its
  spend held out, so no published number rests on a handful of events.
  Published + suppressed spend always reconciles back to the silver
  total. On the seeded run all 12 groups clear the gate (240 silver
  events across 12 campaigns), so nothing is suppressed.

## What it validates

- **Schema**: column presence, types, nullability per table.
- **Completeness**: nulls in key columns.
- **Uniqueness**: duplicate `event_id` values.
- **Ranges**: impressions >= 0, clicks >= 0, spend >= 0,
  `event_ts` inside 2026-09-01 … 2026-11-16.
- **Consistency**: clicks must not exceed impressions.
- **Referential integrity**: every event's `ad_id` and `campaign_id`
  must exist in the dimension tables.
- **Arithmetic**: `spend_usd` must equal `clicks * cpc_usd` (within 0.01).
- **Reconciliation**: gold daily spend must equal silver spend grouped
  the same way (within 0.01).

The bronze fixture plants 14 bad rows on purpose (3 duplicate
event_ids, 3 null campaign_ids, 2 negative spends, 2 rows with clicks
above impressions, 2 unknown ad_ids, 1 future event date, 1 wrong
spend). The pipeline must quarantine all 14, and the report must list
each violation type with its count. Two further rows are late-arriving
(September dates): they stay in silver, flagged.

## Results of a run

```
Bronze events: 254 rows
Silver events: 240 rows
Quarantined rows: 14 rows
Late-arriving rows in silver: 2 rows
Gold daily campaign groups: 193
Silver total spend: $47,910.22
Gold total spend:   $47,910.22
Bronze checks: 3 of 10 passed, 7 FAILED (as designed — the planted rows)
Reconciliation: PASS — gold matches silver on all 193 daily campaign groups
Failure rate: 5.51% (14 of 254 bronze rows quarantined)
Late-arrival rate: 0.83% (2 of 240 silver rows late)
Privacy-safe rollup: 12 of 12 groups published, 0 suppressed, reconciliation PASS
```

## Data contracts and the data-ops agent (added Nov 24, 2026)

- **Data contracts** (`ads_etl/contracts.py`) — a versioned contract for
  each table (bronze, silver, gold): exact columns, types, nullability,
  value ranges, and the owning team. `validate_contract` checks rows
  against the contract before a write is accepted; `detect_drift`
  reports added/removed columns and type changes against the contract on
  file. The seeded run holds on silver and gold; the bronze contract
  flags the 2 planted rows that break it (a null key and a negative
  spend), which is the contract doing its job.
- **Data-ops agent** (`ads_etl/agent.py`, run with `python run_agent.py`)
  — a deterministic, rule-based simulation of the agentic pattern used
  to automate the data operations lifecycle: three specialist agents
  (ingest, quality, governance) call tools (`run_quality_checks`,
  `check_contract`, `inspect_quarantine`, `lookup_lineage`,
  `plan_backfill`), and an orchestrator turns their findings into one
  action plan where every action names its evidence. There is no LLM
  call: the agent is fully reproducible and auditable by design. On the
  seeded run it plans 4 actions — 2 blocks (7 failed bronze checks, 2
  bronze contract violations), 1 fix (top quarantine cause: duplicate
  event_id, 3 rows), 1 watch (2 late-arriving rows in silver) — and
  writes `agent_report.json` and `agent_report.txt`.

## How to run

```bash
pip install -r requirements.txt   # pytest only; everything else is stdlib
python run_pipeline.py
python run_agent.py
python run_engagement_pipeline.py
python run_cost.py
python -m pytest -q
```

`run_pipeline.py` writes the SQLite database to
`ads_tables/ads_etl.db`, the transaction log to
`ads_tables/pipeline_log.json`, `lineage.json`, and a human-readable
`validation_report.txt` in the project root.

## Layout

```
ads_etl/
  data.py        synthetic campaigns, ads, events (seeded) + planted violations
  schema.py      expected schemas + enforcement
  checks.py      data-quality checks (each returns pass/fail + failing rows)
  contracts.py   versioned data contracts + drift detection
  agent.py       deterministic data-ops agent (tools, agents, orchestrator)
  streaming.py   in-memory event consumer (offsets, batches, commit/replay)
  pipeline.py    bronze -> silver -> gold in SQLite, lineage, transaction log
  api_extract.py paginated API extraction: cursor pages, retry/backoff, dedup
  monitoring.py  per-stage timings, failure/late rates, throughput
  cost.py        cost model: scan/compute pricing, partition-pruning
                 savings, full-vs-incremental refresh, recommendations
  privacy.py     minimum-cell-size gate for privacy-safe published aggregates
  partner_onboarding.py  partner audience onboarding: consent gating, opt-outs,
                 hashed identifiers, min-cell-size segment export, audit log
  report.py      renders validation_report.txt
  spec_conformance.py  QA spec checks on served ad responses (SPEC-01 … SPEC-08)
run_pipeline.py  runner
run_api_extract.py runner: API extraction into bronze, writes api_extraction_report.json
run_agent.py     runner: pipeline + data-ops agent, writes agent_report.*
run_cost.py      runner: pipeline + cost model, writes cost_report.*
run_spec_conformance.py  runner: seeded QA run, writes spec_conformance_report.txt
tests/           212 pytest tests
```

## ML infrastructure — feature serving (new, Dec 2026)

Built for an Ads Quality / ML-infrastructure role: the pipeline's clean
silver events now feed a training/serving feature path
(`ads_etl/features.py`, demo in `run_feature_pipeline.py`).

- **Point-in-time features** — `compute_features` builds per-ad vectors
  (impressions, clicks, spend, CTR, 7-day spend, hours since last event)
  using only events with `event_ts <= as_of`, so a feature vector can
  never leak events from after its prediction time. A cold-start ad with
  no events gets an all-zero vector instead of an error.
- **Online feature store** — `OnlineFeatureStore` serves vectors with a
  max-age freshness rule: a stale entry is still returned, but flagged
  stale, never passed off as fresh; `evict_stale` drops expired entries.
- **Training/serving skew gate** — `check_training_serving_skew` compares
  the offline (batch) vector against the served vector and fails when any
  feature drifts beyond 1% relative difference.
- **Serving latency** — `measure_serving_latency` reports p50/p95/p99
  fetch latency over repeated store lookups.

Results of a run (`python run_feature_pipeline.py`, also in
`feature_report.txt`): 30 ads served from 240 clean events; 30/30 pass
the skew gate when the store serves exactly what was trained on; a
drifted ad (one late event after the cutoff) is caught by the gate with
4 mismatched features (impressions +3.9%, clicks +3.9%, spend +4.1%,
7-day spend −9.8%); serving latency over 6,000 fetches is p50 0.0007 ms,
p95 0.0008 ms, p99 0.001 ms; 29 stale entries evicted after the 1-hour
max age. 12 new tests cover the feature logic, the store, the skew gate
and the latency percentiles.

## Live-stream ad delivery (new, Dec 4, 2026)

Built for the Twitch Software Engineer I, Ads role (Greenhouse
8971865002): the posting owns real-time ad delivery, ad measurement
and live shopping on live streams. `ads_etl/live_delivery.py` adds
that delivery path on top of the ad-serving core (see
`LIVE_DELIVERY.md` for the full write-up):

- **Ad breaks** — `schedule_break` places pre-roll / mid-roll /
  post-roll breaks on a stream timeline; overlapping breaks and
  breaks past the stream end are rejected.
- **Pacing** — `PacingTracker` spreads a campaign's daily budget
  evenly across the live event window, so spend tracks the event
  clock instead of front-loading on the opening minutes.
- **Frequency capping** — `FrequencyCap` limits how many times one
  viewer sees one campaign during a stream.
- **AWS-shaped plumbing, simulated locally** — `EventStream` is a
  Kinesis-shaped append-only log (sequence numbers, shard key =
  stream id, replay from a sequence); `DeliveryQueue` is an
  SQS-shaped FIFO queue with visibility timeout and a dead-letter
  queue after 3 failed receives; `AdStore` is a DynamoDB-shaped
  key-value store with conditional writes and TTL expiry.
- **Live shopping** — `attach_product` links a shoppable product card
  to a served ad; clicks on the card are counted.
- **Serving + measurement** — `serve_live_ad` runs one break's
  delivery decision end to end (eligibility, pacing, frequency cap,
  product card, stream + queue publish) and measures the decision
  latency against a 100 ms budget, reporting over-budget decisions
  instead of hiding them; `break_report` measures fill rate,
  impressions and latency per break.

Run: `python -m pytest tests/test_live_delivery.py -q` — 22 tests
passing. Full suite: 120 tests passing.

## API extraction into bronze (new, Dec 6, 2026)

Built for the AbbVie Associate Data Engineer II role, which lists
"interacting with APIs to extract data" as a preferred qualification:
`ads_etl/api_extract.py` adds a paginated source-API extraction path
on top of the bronze → silver → gold pipeline (run with
`python run_api_extract.py`, report in `api_extraction_report.json`).

- **Cursor pagination** — `SimulatedAdApi` serves the seeded events in
  pages of 50 by cursor; `extract_all` walks the chain to the end.
- **Retry with exponential backoff** — a transient failure on a page
  (timeout, 429, 5xx) is retried up to 3 times with delays of 0.5 s,
  1 s, 2 s; a page that still fails raises instead of silently
  accepting partial data. A malformed page (wrong shape) is not
  retried — it is a contract bug, so it raises `ApiResponseError`.
- **Idempotent load** — re-delivered records are deduplicated by
  `event_id`, so a retried page can never double-load bronze; malformed
  records are counted and skipped, not crashed on. The report always
  reconciles: received = kept + duplicates + malformed.
- **Same downstream path** — extracted rows enter bronze through the
  normal loader, so they pass through the same silver quality checks,
  quarantine, and gold build as any other source.

Results of a run (`python run_api_extract.py`): 254 records received
in 6 pages with 1 retry (an injected transient failure on page 1); 3
planted duplicate event_ids deduplicated at extraction, so 251 rows
reach bronze, 240 land in silver, 11 are quarantined, and the report
reconciles. 13 new tests cover pagination, retry/backoff, exhaustion,
dedup across and inside pages, malformed records and pages, resume
from a cursor, empty sources, and the full extract → bronze → silver
flow. Full suite: 132 tests passing.

## Content-engagement batch pipeline (new, Dec 6, 2026)

Built for a data-infrastructure role on a content feed (NewsBreak —
Data Infrastructure Engineer, New Grad): the same streaming ingest,
quality gates, and warehouse discipline, applied to user engagement
events (clicks, reads, impressions, shares) instead of ad events.

- **Streaming ingest** — synthetic content events are produced to the
  `content_events` topic and consumed through the same `EventConsumer`
  (poll / commit / at-least-once replay) as the ad pipeline.
- **ODS → DWD → DWS layers** — ODS keeps raw events; DWD holds
  validated, deduplicated events partitioned by `event_date`, with
  late-arriving rows flagged instead of dropped; DWS holds daily
  per-content aggregates (impressions, clicks, reads, shares, CTR,
  average read dwell) plus a per-user feature table (total events,
  distinct content, total dwell, active days).
- **Backfills** — `backfill(events, start, end)` reprocesses a date
  range; it is idempotent because DWD deduplicates by `event_id`
  before aggregating, and the runner verifies the backfill reproduces
  the DWS rows exactly.
- **Freshness monitors** — `FreshnessMonitor` records when each layer
  last completed and raises an alert when a layer misses its SLA
  (ODS 60 min, DWD 120 min, DWS 180 min), so stale tables are caught
  before they reach dashboards.

Sample run (`python run_engagement_pipeline.py`): 130 events streamed,
122 DWD rows, 8 quarantined (2 duplicate event ids, 2 unknown event
types, 2 negative dwell, 2 null user ids), 2 late-arriving rows kept
and flagged, 56 DWS daily-content rows, 20 user-feature rows,
backfill matches DWS. Full suite: 161 tests passing (132 before the
CTV update + 29 CTV tests).

## CTV attribution + relationship-graph serving (new, Dec 8, 2026)

Built for a Senior Data Engineer role on a connected-TV advertising
platform (Pinterest — tvScientific, Sr. Software Engineer, Big Data):
the same ETL and quality discipline, applied to CTV impressions and
view-through attribution instead of display ad events.

- **CTV attribution** (`ads_etl/ctv_attribution.py`) — household-level
  CTV impressions are validated (null household/campaign/creative,
  negative or over-long view time, bad timestamp, duplicate event id)
  and quarantined with a reason; each conversion is attributed to its
  most recent qualifying impression from the same household inside a
  7-day lookback window, with a 5-second minimum exposure floor, so
  skipped impressions never attribute. Conversions with no qualifying
  impression stay unattributed instead of being dropped. The gold
  attribution table (conversions and revenue per campaign) is built
  with a real SQL `GROUP BY`.
- **Relationship-graph serving** (`ads_etl/ctv_serving.py`) — a batch
  job builds a versioned household <-> campaign <-> creative graph
  from the cleansed impression layer, and the serving layer answers
  relationship-heavy lookups the way an API would: campaigns a
  household has seen, households a campaign reached, creatives per
  campaign, campaigns per creative, and campaigns ranked by household
  reach. Unknown ids raise `KeyError`, so a caller can tell "no such
  household" apart from "no campaigns".
- **Spark mapping** — validation is a filter, the household join is a
  join on `household_id` with a time-range condition, and the gold
  table is a `GROUP BY`; the same logic maps one-to-one onto a Spark
  job. The pipeline runs locally with the standard library only.

Sample run (`python run_ctv_pipeline.py`): 7 impressions in, 4 clean,
3 quarantined, 3 conversions in, 1 attributed (conv-001 -> C1,
$150), 2 unattributed (outside the lookback window / no impression).
Full suite: 161 tests passing (132 existing + 29 CTV tests).

## QA spec conformance for served ads (new, Dec 8, 2026)

Built for a Software Engineer 1 role on an ad platform (Comcast —
FreeWheel): the posting owns planning, designing and building software
and web applications, and working with QA to confirm applications fit
specification and technical requirements. `ads_etl/spec_conformance.py`
adds that QA gate on top of the ad-serving core:

- **Eight rules, stable ids** — SPEC-01 required fields, SPEC-02 format
  allowlist (display / video / native), SPEC-03 duration bounds (video
  5–120 s, display/native carry 0), SPEC-04 tracking URLs (non-empty,
  http(s) only), SPEC-05 budget and bid limits (positive budget, bid
  over 0 and at most $50.00), SPEC-06 targeting names at least one of
  geo / device / channel / audience, SPEC-07 frequency cap is an
  integer of at least 1, SPEC-08 ids are non-empty strings.
- **A verdict per response** — `check_response` returns pass/fail plus
  the list of violations, each naming its rule, field and offending
  value; a malformed response fails SPEC-01 instead of crashing.
- **A QA report per run** — `check_batch` + `render_report` roll a batch
  up into passed/failed counts, violations by rule, and one line per
  response — the same shape as a QA test-results document.

Sample run (`python run_spec_conformance.py`, also in
`spec_conformance_report.txt`): 10 seeded responses checked, 2 pass,
8 fail — one failure per rule, so every SPEC rule is exercised. 16 new
tests cover each rule, optional-field handling, batch counts and report
rendering. Full suite: 197 tests passing (181 before this update + 16).

## Cost optimization for data workloads (new, Dec 8, 2026)

Built for a Big Data Engineer role at Comcast FreeWheel (Req R450194),
which lists monitoring, alerting, incident response, performance
tuning, and cost optimization for data workloads as a required
qualification: `ads_etl/cost.py` prices a pipeline run and recommends
where the money goes (run with `python run_cost.py`, report in
`cost_report.txt` and `cost_report.json`).

- **Cost model** — each stage is priced from measured inputs (rows
  scanned, bytes per row measured from the real rows, wall-clock
  compute seconds) times explicit unit rates. The rates are
  illustrative planning defaults, stated in the code — not a vendor
  price list — and can be replaced with real rates.
- **Partition pruning** — gold is partitioned by `event_date` (50
  partitions on the seeded run); a 7-day dashboard query that prunes
  to 7 partitions pays for 7/50 of a full scan, and the model prices
  the saving.
- **Full vs incremental refresh** — `compare_refresh` prices a full
  gold rebuild against an incremental rebuild over the changed rows
  and recommends incremental when it saves 20% or more.
- **Recommendations** — rule-based, from the measured run: push a
  filter upstream when a stage drops over 20% of what it scans, prune
  a full-partition scan, fix the source when the quarantine rate tops
  5% (quarantined rows are scanned, checked, stored, then reworked by
  hand), and name the priciest stage first.

Sample run (`python run_cost.py`): 254 bronze rows, 240 silver rows,
14 quarantined (5.5%), 193 gold groups; pipeline cost per run
$0.000001809 at the illustrative rates (the seeded run is tiny, so
absolute dollars are fractions of a cent — the ratios are the point);
an incremental gold refresh over the last 7 days (46 of 240 rows)
saves 81% over a full rebuild, and a 7-day pruned read pays 7/50 of a
full scan. Linearly extrapolated to 10,000,000 events/day the run
would cost $0.07, with the incremental refresh saving $0.02 per run —
labelled as an extrapolation, not a measured run. 20 new tests cover
the arithmetic, pruning, refresh comparison, recommendations, and
report reconciliation. Full suite: 197 tests passing.

## Partner audience onboarding with consent handling (new, Dec 9, 2026)

Built for a Senior Software Engineer, Ads Product Engineering role at
Reddit (Greenhouse 8433650), which requires integrating third-party
platforms through secure data exchange and audience onboarding, and
privacy-compliant processing with consent / opt-out handling under
GDPR and CCPA: `ads_etl/partner_onboarding.py` models that flow in
standard-library-only Python over seeded, synthetic data.

- **Partner registry** — partners register with a region (EU / US /
  OTHER) and the purposes they may use data for (targeting,
  measurement, personalization); unknown regions, purposes, or
  duplicate ids are rejected.
- **Consent gating** — a record is onboarded only when the partner is
  registered, the purpose is allowed for that partner, the user gave
  explicit consent for that purpose, and the user has not opted out.
  Every rejection names its reason ("no consent record on file",
  "no consent for purpose 'targeting'", "user opted out").
- **Hashed identifiers** — every raw identifier is normalised and
  SHA-256 hashed before storage or sharing; no raw email or device id
  ever appears in an accepted record, an exchange payload, or the
  audit log.
- **Opt-out** — opting out removes the user from every onboarded
  segment and blocks later onboarding; re-consenting re-allows it.
- **Segment export** — exports apply the same minimum-cell-size gate
  as `privacy.py`: a segment with fewer than 5 members is suppressed,
  not published.
- **Audit log** — every registration, consent, onboarding decision,
  opt-out, and export is logged with a sequence number, so any
  decision traces back to the consent record behind it.

15 new tests cover consent gating, opt-out removal and re-consent,
hashing, idempotent re-onboarding, min-cell-size suppression, and the
audit trail. Full suite: 212 tests passing (197 before this update + 15).

## Versioned Ads API contracts and microservice orchestration (new, Dec 9, 2026)

Built for a Software Engineer, Ads role at Reddit (Greenhouse 8460679),
whose PERM-format special skill requirements are distributed systems
architecture, high-concurrency backend development, microservices design
and orchestration, relational and NoSQL data modeling, event-driven
architecture, cloud infrastructure, scalability and performance tuning,
containerization and deployment automation, API design and contract
management, and big data processing and ETL pipelines:
`ads_etl/ad_api.py` covers the API-design, high-concurrency and
orchestration parts in standard-library-only Python.

- **API contracts** — `ContractRegistry` holds versioned endpoint
  contracts (request/response schemas); `check_compat` proves a new
  version is backwards compatible: it may add optional fields, but it
  may not drop a required field, change a field type, or make an
  optional field required.
- **Idempotent writes** — `IdempotencyStore` records a create call's
  result under a client-supplied key, so a retried request (the normal
  shape of at-least-once delivery) returns the stored result instead of
  creating a duplicate ad; reusing a key with a different payload is a
  conflict. The store is thread-safe, so concurrent retries create the
  ad exactly once.
- **Rate limiting** — `RateLimiter` is a per-client token bucket, the
  performance-tuning guard in front of a high-concurrency backend; the
  clock is injected so the behaviour is deterministic in tests.
- **Circuit breaker** — `CircuitBreaker` trips open after N consecutive
  downstream failures and half-opens after a cooldown, so one flaky
  service cannot cascade through the ads backend; a probe success closes
  it, a probe failure re-opens it.
- **Saga orchestration** — `create_campaign_saga` runs a campaign create
  across three services (ads, budget, targeting) as a saga: each step
  has a compensating action, and the first failure runs the
  compensations in reverse order so no partial campaign is left behind;
  a compensation that itself fails is recorded, not hidden.

26 new tests cover contract validation and compat checks, idempotent
retries (including 8 concurrent threads), token-bucket refill and
per-client isolation, breaker open / half-open / close transitions, and
saga commit, reverse compensation and compensation failure. Full suite:
238 tests passing (212 before this update + 26).

## Honest limits

- The API source is simulated in-process (seeded, deterministic): it
  proves the pagination, retry, dedup, and resume logic, not a live
  vendor API, and there is no HTTP client, auth, or rate-limit header
  handling behind it.
- The data is synthetic and small (254 events); nothing here proves
  performance at advertising scale.
- The "streaming" consumer is in-memory and single-process: it shows
  offset/commit/replay logic, not a real distributed stream.
- Gold is built with SQLite, not a distributed engine; the SQL
  patterns (joins, `GROUP BY`, window-free aggregation) transfer, but
  the engine does not.
- Checks run on the full bronze batch in Python; a production pipeline
  would run them incrementally and alert on failure-rate thresholds
  instead of only reporting them.
- The data-ops agent is a deterministic simulation of agentic patterns
  (tool use, planning, multi-agent orchestration) with explicit rules
  and no model call; it demonstrates the workflow and its audit trail,
  not a live LLM agent.
- The feature store is in-memory: its latency numbers measure
  in-process dict lookups, not network serving, and there is no Kafka,
  Flink, or real online feature store behind it.
- Live delivery is an in-memory model, not a production ad server:
  no Go, TypeScript/React, or real AWS (DynamoDB, Lambda, SQS,
  Kinesis) is used, and the latency numbers are measured on this
  machine, not on a live fleet.
- The cost model prices a 254-row seeded run with illustrative rates:
  absolute dollars are fractions of a cent and the 10M-events/day
  figure is a linear extrapolation, not a measured run. It proves the
  pricing and recommendation logic, not a real cloud bill.
- Partner onboarding is an in-memory model: no real partner API, no
  encryption at rest, and GDPR/CCPA are modelled as consent/opt-out
  rules only — not legal advice, and no Go, Scala, or real AWS service
  is used here.
- The versioned API contracts, idempotency store, rate limiter,
  circuit breaker and saga are in-memory, single-process models: they
  prove the contract-compat, exactly-once, token-bucket, breaker and
  compensate-on-failure logic, not a production schema registry,
  distributed idempotency store, rate-limiting service, or distributed
  transaction. There is no HTTP server and no Go, Scala, or Thrift.

## Buyer-cloud audience segment warehouse (added Dec 14, 2026)

`ads_etl/buyer_segments.py` models a buyer-side data platform job:
synthetic ad events land raw, are deduplicated and validated into a
modeled fact table (bad rows quarantined with reasons, late events kept
and flagged), and roll up by audience segment with real SQL joins
against a segment dimension. Segment spend reconciles to the fact
table. Run `python3 run_buyer_segments.py`; 5 tests in
`tests/test_buyer_segments.py` (243 tests pass across the full suite).
SQLite stands in for the warehouse; no broker or cloud service is called.
