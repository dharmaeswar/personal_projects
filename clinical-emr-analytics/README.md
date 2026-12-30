# Clinical EMR Analytics

A portfolio project for the **HCA Healthcare — Senior Product Analyst
(Nashville, TN, Job 18510129)** application. It builds the analytics the
posting describes over synthetic EMR data: ingest clinical feeds,
standardize them to a common vocabulary, apply data-quality rules with
quarantine, run root-cause analysis on the defects, compute clinical
quality measures, and publish standardized reports and a dashboard —
across the full data-analytics project lifecycle (requirements,
design, implementation, support).

**All data is synthetic and seeded.** Patient references are opaque
`PAT-###` IDs; there are no names, dates of birth, MRNs, or real health
records. Nothing here is a claim about any real company's systems, and
nothing here is healthcare employment experience — it is a demo-scale
analytics pipeline, not a production clinical system.

## What it does

- **Ingest** (`emr_analytics/ingest.py`) — loads four CSV feeds
  (encounters, vitals, labs, medications). Malformed rows are reported
  with line number and reason, never silently dropped.
- **Standardize** (`emr_analytics/standardize.py`) — maps the feeds to
  one common vocabulary before anything is judged: Fahrenheit vitals
  convert to Celsius, lab aliases (`HGB`, `A1C`, `LDL`) map to
  canonical test names, medication doses convert to milligrams where
  the unit allows it. Ranges are always applied in canonical units.
- **Quality rules** (`emr_analytics/quality.py`) — six named rules:
  unknown encounter, future timestamp, out-of-range value, duplicate
  observation, lab result before collection, invalid dose. A failing
  row is quarantined with every rule that caught it; nothing invalid
  reaches the measures or the dashboard.
- **Root-cause analysis** (`emr_analytics/root_cause.py`) — groups
  quarantined rows by feed and rule, ranks them, and attaches a
  candidate cause and a suggested fix for each pattern. Causes are
  labelled candidates, not proven facts.
- **Measures** (`emr_analytics/measures.py`) — vitals completeness
  (83.33%), median lab turnaround (3.79 hours), medication
  reconciliation coverage (100%), data-quality pass rate (87.5%),
  return visits within 30 days (25%). Each is a documented
  denominator/numerator pair over clean rows only.
- **Reports and dashboard** (`emr_analytics/reports.py`) — four
  standardized report definitions (daily quality snapshot, lab
  turnaround, medication reconciliation, data-quality register) and a
  Tableau / Power BI-style dashboard spec, rendered as a static HTML
  dashboard. BigQuery Standard SQL for the same measures lives in
  `emr_analytics/sql/measures.sql`.
- **Lifecycle** (`emr_analytics/lifecycle.py`) — requirements, design,
  implementation, and support run as explicit phases with a run log,
  so a failed run can be resumed and audited.

## Demo

```bash
python run_pipeline.py
```

Runs the full lifecycle on `data/` and writes `output/run_report.json`,
`output/dashboard.html`, and `output/dashboard_spec.json`. On the
seeded data: 96 rows loaded, 12 quarantined (5 vitals, 4 labs,
3 medications), 4 measures computed, 10 root-cause findings.

## Tests

```bash
python -m pytest
```

31 tests: ingest/standardization, every quality rule, quarantine
counts, root-cause ranking, all five measures, the four report
definitions, the dashboard render, the BigQuery SQL structure, and
the full lifecycle with artifacts.

## Honest limits

- Synthetic demo data; the feeds are small CSVs, not live EMR extracts.
- The dashboard is a static HTML page, not a live Tableau/Power BI
  workbook; the SQL is reference BigQuery SQL, not executed against
  BigQuery.
- The return-visit rate is a 30-day return proxy, not a clinical
  readmission rate — the data has no admission/discharge linkage.
- Root causes are candidate explanations from the defect pattern,
  not findings confirmed with a source-system owner.

## Lab insights module (Dec 15, 2026)

`emr_analytics/lab_insights.py` adds an associate data-science workflow over
synthetic lab results: validity cleaning with quarantine reasons, abnormal
flags against reference ranges, a two-proportion z-test comparing abnormal
rates between sites, a from-scratch logistic predictive score (standardized
value + age), and dashboard-ready aggregates by test and site. Covered by
`tests/test_lab_insights.py` (10 tests).

## LIMS/LIS workflow module (Dec 15, 2026)

`emr_analytics/lims_workflow.py` models the software side of a laboratory
information system over synthetic genetic-test accessions: a strict state
machine (received -> in_lab -> resulted -> reviewed -> released, quarantine
from any pre-release state), result validation (call, coverage >= 30x,
variant allele fraction rules), an audit trail per accession, JSON REST
release payloads, and a board summary. Inconclusive results cannot be
released. Covered by `tests/test_lims_workflow.py` (10 tests; 51 total).

## Clinical survival module (Dec 17, 2026)
`emr_analytics/survival.py` adds Kaplan-Meier estimation with censoring, median survival, two-group log-rank testing, and grouped summaries over synthetic time-to-event data. Covered by `tests/test_survival.py`.

## Oncology extraction validation module (Dec 19, 2026)

`emr_analytics/oncology_extraction_validation.py` was added for a Flatiron
Health Applied AI Data Scientist application: apply an AI system to
unstructured medical notes, then validate the AI-generated research
dataset for fitness-for-use. Over 9 synthetic oncology notes with gold
labels it extracts diagnosis, stage, biomarker, treatment and progression
(deterministic rule-based stand-in for an internal/off-the-shelf LLM; no
LLM or real patient data), handles negated progression and not-started
treatment, and reports per-concept precision/recall/F1 (overall precision
1.0, recall 0.886, F1 0.939 — one note's synonyms are missed on purpose),
subgroup recall slices as a bias/health-equity check (site_a 1.0 vs
site_b 0.778), a de-identification scan for identifier-shaped strings,
and a plain-words fitness verdict. Covered by
`tests/test_oncology_extraction_validation.py` (8 tests; 66 total).

## Injury surveillance module (Dec 2026)

`emr_analytics/injury_surveillance.py` adds epidemiology calculations
for observational injury data: crude and age-standardized incidence
rates, rate ratios and odds ratios with 95% confidence intervals,
linear trend, pre/post intervention effect, and report-ready
surveillance tables. Synthetic demo only; 76 pytest tests pass total.

## Backend/Data update (Dec 24, 2026)
`emr_analytics/backend_data.py` adds synthetic scalable ingestion batches, ETL transforms, shard routing, replication-lag health, observability/alerting metrics, performance reporting, and sensitive-data masking. 10 new tests; 86 total pass.

## Causal intervention module (Dec 30, 2026)
`emr_analytics/causal_intervention.py` adds synthetic healthcare intervention analysis for a Cohere Health Data Scientist application: difference-in-differences with Welch-style SE and 95% CI, pre-trend slope check, trend identification, and a plain-words narrative naming parallel-trends/no-confounding limits. Synthetic aggregates only — no real claims/EHR data. Covered by `tests/test_causal_intervention.py` (6 tests).
