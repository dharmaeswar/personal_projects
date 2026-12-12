# GenAI Insurance Analytics Pipeline

An automated analytics pipeline for a group-benefits (disability / life)
book — the kind of proof-of-concept a Data Scientist II builds in an
innovation hub: synthetic policy, claim and premium feeds are ingested
from files, integrated into a SQLite warehouse, modeled with complex
SQL, analyzed with regression and clustering, explained by a GenAI
layer, served through a REST API, and published as static-visualization
reports with artifacts in an S3-style store.

**All data is synthetic and seeded (seed 42).** No real policyholder,
employer, claim or premium data is used, and nothing here is a claim
about any real insurer or person.

## Runs locally, without AWS, an LLM, or a database server

No live cloud account, LLM, or database server is installed here, so
the project runs on the Python standard library plus pytest. Every
stand-in names the production equivalent it mirrors, and the code says
where the local stand-in ends:

| This project (local) | Production equivalent |
|---|---|
| `ingest.py` — CSV feeds -> SQLite staging tables | File I/O + database integration (DB2 / SQL Server / Teradata) |
| `store.py` — `ArtifactStore` addressed with `s3://` paths | boto3 S3 `put_object` / `get_object` / `list_objects_v2` |
| `analytics.py` — multi-table SQL, OLS regression, k-means | Complex SQL, statistical modeling, feature selection |
| `genai.py` — deterministic stand-in generator + groundedness check | Hosted LLM behind the same `generate()` interface |
| `api.py` — stdlib `http.server` REST API | FastAPI service exposing pipeline runs and summaries |
| `report.py` — text tables, ASCII charts, CSV/JSON reports | Static data visualization for leadership review |
| `experiments.py` — seeded A/B test, diff-in-diff, ablation | Online experiments, causal analysis, KPI instrumentation |
| `agentic.py` — retrieval, tools, orchestration, HITL, events, eval | Agentic AI: RAG, structured tool use, human-in-the-loop, LLMOps |
| `pipeline.py` — ordered steps, run manifest, one retry | Automated analytics pipeline orchestration |

## What it does

- **File I/O ingest** (`ingest.py`) — reads `policies.csv`,
  `claims.csv`, `premiums.csv` from `data/` into SQLite staging
  tables with source + ingested-at stamps. Bad rows (bad dates,
  negative amounts, claims referencing unknown policies) are
  quarantined with a reason, never silently loaded.
- **Database integration** (`analytics.py`) — the claims mart joins
  claims to policies and premiums across three tables; loss ratio by
  product is computed in separate CTEs so the join never double-counts.
  Row counts and claim totals are reconciled between staging and mart.
- **Statistical modeling** (`analytics.py`) — OLS regression of claim
  duration on claim amount, correlation-based feature ranking
  (amount, lives covered, monthly premium), and k-means segmentation
  of claims by amount and duration.
- **GenAI explanations** (`genai.py`) — a deterministic stand-in
  generator writes a plain-language explanation of each claim outcome
  from its source facts. Every explanation is groundedness-checked
  before publication: each number it cites must appear in the source
  facts, and any number with no source match is flagged as a
  hallucination.
- **REST API** (`api.py`) — `GET /health`, `GET /runs`,
  `GET /claims/<id>/summary`, `POST /pipeline/run`.
- **Static visualization** (`report.py`) — loss-ratio tables, ASCII
  bar charts of claims paid by product, regression and segment
  summaries, plus CSV/JSON reports.
- **Agentic claims servicing** (`agentic.py`) — a deterministic agent
  over the same seeded book: retrieval over policy wording and claims
  guides with per-claim citations, structured tool use through a
  scope-checked registry (`lookup_policy`, `claim_summary`,
  `premium_summary`) with an audit log, orchestration
  (plan → retrieve → tools → compose → validate), a human-in-the-loop
  gate that pauses payment recommendations at or above $10,000 until
  a reviewer approves or rejects, an event queue where a `claim_filed`
  event triggers an agent run, and an evaluation harness reporting
  groundedness rate, citation coverage, tool success rate, approval
  routing, and max run latency.
- **LTC fraud-pattern detection** (`fraud.py`) — a synthetic
  long-term care claims corpus with seeded fraud labels, a
  classification model for fraud risk (duplicate billing,
  elimination-period, benefit-cap, benefit-period and provider-burst
  features), anomaly detection on claim amounts within each care
  setting, and a RAG explanation of each flagged claim that cites
  the matching fraud-guide documents and is groundedness-checked.
- **Automation** (`pipeline.py`) — seed -> ingest -> mart view ->
  analytics -> GenAI explanations -> experiments -> report, with a run
  manifest (timings, row counts, retry record) stored as an artifact.
- **Experiments and causal analysis** (`experiments.py`) — a seeded A/B
  test of the GenAI explanation layer (does showing the explanation
  change claim-handling time?), a difference-in-differences read of
  the approval-rate KPI around a staged rollout to one product line,
  and an ablation over the explanation itself (which cited facts
  carry the information). Effects are estimated with a bootstrap 95%
  confidence interval and a permutation p-value; the seeded true
  effects are stated in the module so the estimators can be checked
  against them.

## How to run

```bash
pip install -r requirements.txt   # pytest only
python run_pipeline.py            # full pipeline + printed report
python run_experiments.py         # A/B, diff-in-diff, ablation only
python run_agent_demo.py          # agentic claims-servicing demo + eval
python -m pytest -q               # 32 tests
```

`run_pipeline.py` writes `output/warehouse.db`,
`output/analytics_report.{json,txt}` and artifacts under
`artifacts/genai-analytics-artifacts/` (reports + run manifest).

## Results of the run (real run, Dec 5, 2026)

```
Seeded: 60 policies, 180 claims, 720 premium rows
Ingested: 60 / 180 / 720, 0 quarantined
Claims analyzed: 180
Average claim duration: 88.37 days
Average claim amount: $12,619.77
Approval rate: 60.0%
Loss ratio: STD 0.6861, Life 0.6682, LTD 0.6193
Duration regression on amount: slope=-0.0003, intercept=92.54, R2=0.0022
Feature ranking (correlation with duration): premium_monthly -0.2035,
  amount -0.0474, lives_covered -0.0446
Claim segments (k-means, k=3): sizes [52, 63, 65]
GenAI explanations: 180/180 grounded
Reconciliation: row counts PASS, amounts PASS, all claims have a policy PASS
Tests: 24 passed, 0 failed

Experiments (seeded simulation — see the module for the true effects):

```
A/B test (n=180, treatment 90 / control 90):
  Mean handling days: treatment 85.15, control 88.25
  Effect: -8.03 days (95% CI -10.58 to -5.58, permutation p=0.0005)
  Seeded true effect: -6.0 days
Diff-in-diff on approval rate (LTD rollout vs STD/Life):
  Treated change: 0.0571, control change: 0.0066, DiD: 0.0505
  (seeded lift 0.05)
Explanation ablation (mean completeness, 4 required facts):
  full: 1.000, grounded 1.000; no_premium: 0.750; no_duration: 0.750
```
```

## Updated Dec 6, 2026 — agentic claims servicing (Manulife / John Hancock Senior ML Engineer, JR26111143)

New module `genai_pipeline/agentic.py` plus `tests/test_agentic.py`
(8 tests) and runner `run_agent_demo.py`. Real run of the demo:

```
Q: What is the status of claim C0001?
Status: complete | grounded: True | citations: ['GUIDE-CLAIMS-004']
Q: ... (amount raised to $25000.00)
Status: awaiting_approval (human-in-the-loop gate) -> approved
Event claim_filed C0002 -> run status: awaiting_approval
Evaluation harness (3 seeded cases):
  groundedness_rate: 1.0, citation_coverage: 1.0,
  tool_success_rate: 1.0, approval_routing_correct: True
Tests: 32 passed, 0 failed (was 24 before the update)
```


## Updated Dec 6, 2026 — LTC fraud-pattern detection (Manulife / John Hancock Associate Data Scientist, AI — Long-Term Care, JR26110981)

New module `genai_pipeline/fraud.py` plus `tests/test_fraud.py`
(10 tests) and runner `run_fraud_demo.py`. It adds the fraud
detection the role centers on: a synthetic long-term care claims
corpus (124 claims, 12 seeded fraud cases), a classification model
for fraud risk (weighted score + sigmoid over duplicate billing,
elimination-period, benefit-cap, benefit-period and provider-burst
features), anomaly detection (amount z-score within each care
setting), and a RAG explanation of each flagged claim that retrieves
the matching fraud-guide documents and is groundedness-checked
before it is shown. Real run of the demo:

```
Claims scanned: 124 | Fraud seeded: 12 | Flagged: 19 (TP 12, FP 7, FN 0)
Anomalies (|z| >= 2.5): 2
Precision: 0.6316  Recall: 1.0000  F1: 0.7742
Top flagged claim: L0111 (nursing facility, fraud probability 0.99, anomaly: True)
Explanation: Claim L0111 for 19804.78 against a monthly benefit of 9500.00
  is flagged with fraud probability 0.99. Signals: monthly benefit cap.
  Days since onset are 226 against elimination days of 90; benefit months
  used are 50 of 60 allowed. Amount z-score is 5.39.
Citations: ['GUIDE-LTC-CAP']  Grounded: True
Tests: 42 passed, 0 failed (was 32 before the update)
```

The 7 false positives are all members of the seeded provider-burst
cluster (PRV-001, June 2025) flagged for review with the burst —
that is the intended behaviour of a fraud queue, and the report
states the precision honestly instead of hiding it.

## Honest limits (stated in the code)

- Synthetic data only; the GenAI layer is a deterministic template
  stand-in, not a hosted LLM, and the S3 store, database and API are
  local stand-ins — no live AWS calls, no real model deployment, no
  production traffic, and no claim about any real company's systems.
- The regression is weak (R2 = 0.0022): claim amount barely predicts
  claim duration in this synthetic data, and the report says so
  instead of dressing it up. The pipeline demonstrates the modeling
  workflow; it is NOT claimed as job experience — production GenAI
  ownership and insurance-domain job experience stay gaps (see the
  application package NOTES.md).
- The experiments are simulations, not real experiments: the A/B
  outcomes and the KPI panel are seeded synthetic data with stated
  true effects, no real users were assigned, and the -8.03-day
  estimate is one noisy draw around the seeded -6.0-day effect. The
  project demonstrates the experimental method (random assignment,
  baseline adjustment, bootstrap CIs, permutation tests, diff-in-diff,
  ablations), not a finding about any real product change.

## Updated Dec 12, 2026 — agency renewal-risk model (Applied Systems Data Scientist, req 2026-7996)

New module `genai_pipeline/renewal_model.py` plus
`tests/test_renewal_model.py` (8 tests). End-to-end predictive modeling
for an insurance agency book, on 2,400 synthetic seeded policies across
24 monthly scoring snapshots:

- **Leakage guards** — features are as-of the scoring date; post-outcome
  fields (`renewed`, `post_renewal_premium`,
  `days_to_renewal_decision`) are refused by name, and the train/test
  split is by time (months 0–17 train, 18–23 test), never random.
- **Class imbalance** — non-renewals are ~13% of the book; training is
  class-weighted and the decision threshold is chosen for a recall
  floor (flagging likely lapses for agent outreach), not left at 0.5.
- **Evaluation** — ROC-AUC, PR-AUC, precision/recall at the chosen
  threshold, and calibration by predicted quintile. Class weighting
  deliberately shifts raw probabilities, which the calibration table
  shows honestly instead of hiding.
- **Forecasting** — monthly renewal volume by linear-trend +
  seasonal-naive blend, scored by MAPE on held-out months.

Real run (`python -m genai_pipeline.renewal_model`): renewal rate
0.872, ROC-AUC 0.793, PR-AUC 0.955, threshold 0.40 giving precision
0.928 / recall 0.828 on the 600-policy holdout; top drivers tenure
(+0.655), premium change (−0.349), coverage gap (−0.341); 3-month
renewal forecast MAPE 0.056 on held-out months. Tests: 40 passed
(was 32 before the update).

Honest limits: standard-library logistic regression (gradient descent)
stands in for scikit-learn / XGBoost / LightGBM behind the same
feature and evaluation contract; no MLflow/Vertex AI registry, no
hosted LLM, and no production deployment is claimed. The RAG/LLM
evaluation side of the role maps to `agentic.py` above (groundedness
and citation-coverage harness, deterministic stand-in generator).
