# Marketplace Intelligence Data Platform
#
# A portfolio project for a Software Engineer II, Data Engineering role
# (Uber Global Intelligence / Data Platform style). It builds the data
# foundation a competitive-intelligence team needs: heterogeneous EXTERNAL
# sources (competitor pricing feeds, demand-signal APIs) plus INTERNAL
# aggregates, integrated into durable, contracted, quality-checked models
# that analysts and ML systems can trust.
#
# All data is synthetic and seeded. No real company, competitor, trip, or
# pricing data is used, and nothing here is a claim about any real company.
#
# ## Problem statement
#
# Marketplace teams need trusted answers — how competitor prices move by
# zone and day, where demand is surging, which zones are underserved — but
# the data arrives from sources that disagree: an external pricing feed
# that renames columns between versions, a demand-signal API that pages
# and fails transiently, and internal aggregates in yet another shape.
# Raw rows land with missing keys, duplicated deliveries, late arrivals,
# and prices that make no sense. Ad-hoc queries against the raw feeds are
# slow and disagree with each other.
#
# This project fixes that with a contracted, quality-checked pipeline:
#
# - **External-source integration** — CSV feeds and a paginated JSON API
#   are ingested through one adapter interface, with schema versions
#   tracked per source and per batch, so an evolving feed never silently
#   changes what lands downstream.
# - **AI-assisted schema mapping** — a mapper proposes field mappings
#   with a confidence score (exact match, known synonym, normalised
#   fuzzy match). Structured-output validation then checks every mapped
#   record against the target schema (required fields, types, enums);
#   low-confidence fields go to a human-review queue instead of being
#   guessed into the warehouse. The mapper is deterministic and
#   rule-based here; in production the same interface fronts an LLM
#   call, and the confidence + validation + review gates are the
#   safeguards that make the LLM output safe to load.
# - **Data contracts** — every dataset has a contract (schema, freshness
#   SLA, completeness floor, allowed evolution). Breaking schema changes
#   are rejected before load; additive changes are accepted and logged.
# - **Incremental ETL with orchestration** — a small DAG runner
#   (validate -> map -> contract -> quality -> load -> reconcile ->
#   publish) with topological ordering, one retry per failed task, and
#   run state recorded so a failed run resumes instead of restarting.
#   Loads are incremental on an event-date watermark and idempotent on
#   the natural key, so re-running a batch or backfilling a date range
#   never double-counts.
# - **Durable data models** — a zone dimension with SCD Type 2 history,
#   a competitor dimension, and a fact table grained at
#   zone + snapshot date + source + competitor, with declared keys and
#   relationships.
# - **Data quality + observability** — missing, duplicated, delayed and
#   inconsistent rows are quarantined with a reason, never silently
#   loaded; source-to-warehouse reconciliation checks row counts and
#   price totals; a run report records every check.
#
# ## Layout
#
# ```
# marketintel/
#   sources.py         external CSV / JSON-API / internal adapters
#   schema_mapping.py  AI-assisted mapping, confidence, review queue
#   contracts.py       data contracts, schema-evolution checks
#   quality.py         validation, quarantine, reconciliation
#   warehouse.py       SQLite models, incremental load, backfill
#   pipeline.py        DAG orchestration, run state, recovery
#   catalog.py         dataset catalog generation
# run_pipeline.py      CLI entry point (writes market_report.json, CATALOG.md)
# data/                synthetic seeded feeds
# tests/               pytest suites
# ```
#
# ## Run it
#
# ```bash
# python -m pytest -q
# python run_pipeline.py
# ```
#
# ## Strategic-intelligence signal scanning (new, Nov 2026 — built for a Chubb Senior Analyst, Strategic Intelligence role)
#
# The analyst-facing half of the platform: a seeded feed of external signals
# (VC funding, analyst reports, tech-community chatter, competitor news,
# filings/disclosures, regulatory notes) is scored, triaged, and turned into
# a weekly brief and deep dives for AI, Data & Analytics strategy.
#
# - `marketintel/signals.py` — `Signal` dataclass with relevance / novelty /
#   reliability ratings; `score_signal` (weighted 0.4 / 0.3 / 0.3, fully
#   reproducible); `triage_signals` (route >= 0.70 to technical and strategy
#   teams, watchlist >= 0.45, the rest logged as noise); `weekly_brief`
#   (counts by kind and topic plus the top 5 signals); `deep_dive` (dated
#   timeline, key findings, implications that each name their signal kind,
#   and open questions for what the feed cannot answer); `scan_coverage`
#   (kinds, sources and topics covered, routed/noise share);
#   `signals_to_raw_records` (routed signals become `RawRecord` rows so the
#   mapper, contract and quality stages handle them like any external source).
# - `run_intel_scan.py` — CLI entry point, writes `intel_scan_report.json`.
# - `tests/test_signals.py` — 17 tests.
#
# ## Measured results (seeded fictional feed, `intel_scan_report.json`)
#
# - 14 signals scanned across all 6 kinds and 4 topics (AI 5, Data 4,
#   Analytics 3, Insurance 2) from 10 sources.
# - Triage: 11 routed to strategy teams (routed share 0.786), 2 watchlist,
#   1 filtered as noise (a low-reliability hype thread, SIG-08).
# - Top signal: SIG-01, fictional Beacon Analytics Series B for insurance
#   claims copilots, score 0.875; deep dive on Beacon Analytics / AI covers
#   2 signals with a dated timeline.
#
# ## Business Analytics (new, Dec 2026 — built for a Thumbtack Sr. Data Scientist, Business Analytics role)
#
# The analyst-facing half a Business Analytics team owns: one governed
# definition per company metric, dashboards leadership trusts, deep dives
# that explain a move, and a revenue forecast the planning process can
# rely on — for a two-sided home-services marketplace.
#
# - `marketintel/business_analytics.py` — `METRICS` registry (one
#   definition per metric: requests, contact rate, hire/conversion rate,
#   revenue per request, take rate, revenue); `compute_metrics` (weekly
#   rows become the governed rates); `decompose_revenue_change` (a revenue
#   move split exactly into a volume effect and a revenue-per-hire
#   effect); `category_breakdown` (revenue share by service category);
#   `forecast_revenue` (linear-trend forecast with a holdout MAPE, the
#   same shape as a company revenue forecasting model); `dashboards`
#   (Executive Summary, Marketplace Health, Revenue Forecast — metric
#   lists, owners, refresh cadence); `answer_question` (AI-assisted
#   self-serve: deterministic rule-based natural-language lookup over
#   the metric registry, with unknown questions queued for human review
#   instead of guessed at); `business_analytics_report` (one-call report).
# - `run_ba_demo.py` — CLI entry point, writes `ba_report.json`.
# - `tests/test_business_analytics.py` — 12 tests.
#
# ## Measured results (seeded 12-week marketplace, `ba_report.json`)
#
# - 14,610 requests, 8,067 contacts, 2,836 hires, $191,430 revenue;
#   contact rate 0.5522, hire rate 0.3516, overall conversion 0.1941,
#   revenue per request $13.10, take rate 0.1607.
# - Deep dive, weeks 1–6 vs 7–12: revenue $85,725 → $105,705 (+$19,980),
#   split exactly into a $19,980 volume effect and a $0.00 value effect —
#   revenue per hire is $67.50 in both halves, so the move is more hires.
# - Forecast: linear trend, holdout MAPE 0.020 on the last 4 weeks;
#   weeks 13–16 forecast $19,511.59 → $21,154.25.
# - Self-serve answers "What is our contact rate?" (0.5522) and queues
#   "How is the weather in Buffalo?" for human review.
#
# ## Supply-demand balance & pricing experiments (new, Dec 8, 2026 — built for a Turo Data Analyst role)
#
# The analyst-facing half a Data Analyst on a two-sided vehicle-sharing
# marketplace owns: how much guest demand each zone has against how many
# host cars are listed, which zones are underserved, what price move the
# balance supports, and whether a pricing experiment actually moved
# booking conversion.
#
# - `marketintel/marketplace_balance.py` — `seed_zone_days` (14 seeded
#   days x 5 zones of synthetic marketplace activity: listed cars,
#   searches, bookings, price); `compute_balance` (per-zone utilization,
#   searches per listed car, booking conversion, revenue; underserved /
#   balanced / oversupplied flags); `price_recommendation` (rule-based
#   +/-7.5% price move per zone with the reason in plain words);
#   `analyze_price_experiment` (two-proportion z-test on booking
#   conversion with lift, 95% CI, p-value, sample-size adequacy vs the
#   MDE, and a sample-ratio-mismatch check); `balance_report` (one-call
#   report with an exec summary).
# - `run_balance_demo.py` — CLI entry point, writes `balance_report.json`
#   and `balance_report.txt`.
# - `tests/test_marketplace_balance.py` — 16 tests.
#
# ## Measured results (seeded 14-day marketplace, `balance_report.json`)
#
# - 15,710 bookings earned $1,053,750.16 across 5 zones.
# - Underserved: Airport (3.75 searches per car, 97.0% utilization) and
#   University (2.52 searches per car, 83.1% utilization) — both get a
#   +7.5% price recommendation. Oversupplied: Suburbs (27.9% utilization)
#   gets -7.5%. Downtown and Waterfront are balanced and hold price.
# - Pricing experiment (Airport, +7.5% price): control 38.0% vs treatment
#   40.9% booking conversion, lift +2.92pp, p=0.00004, 95% CI [1.54, 4.30]pp,
#   adequately powered for a 2pp MDE — decision: ship.
#
# ## Honest limits
#
# - The "AI" mapper is deterministic and rule-based, not a live LLM call:
#   it demonstrates the mapping interface, confidence scoring,
#   structured-output validation and human-review gate that would wrap a
#   real LLM in production. No LLM is called and no API key is needed.
# - The JSON API source is simulated in-process (paged dicts with an
#   injected transient failure), not a real HTTP service; the retry and
#   pagination logic is the part being demonstrated.
# - The warehouse is SQLite, not Spark/Databricks; the grain, keys,
#   incremental-load and reconciliation patterns are the same ones a
#   Spark job would use, and the PySpark equivalents are named in the
#   module docstrings.
# - Demonstrated on tens of synthetic rows, not at production scale.

## Seller payout risk (Dec 14, 2026 — Walmart Marketplace Payments style)
- `marketintel/seller_payout_risk.py` scores 600 synthetic sellers from tenure, refunds, disputes, payout size, and account changes; release/review decisions, AUC, calibration bins, payout at risk.
- `run_seller_payout_demo.py` prints the report. `tests/test_seller_payout_risk.py` has 7 tests.

## Plan competitive intelligence (Dec 2026)
`marketintel/plan_competitive_intelligence.py` standardizes synthetic external plan filings and internal membership, quarantines duplicate/invalid rows, and emits reusable comparison rows: premium vs market median, member share, deductible, affordability flag, with share reconciliation. Tests: `tests/test_plan_competitive_intelligence.py`.
