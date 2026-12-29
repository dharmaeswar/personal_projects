# Compliance Model Risk Validator

Independent validation of the models a compliance team relies on — the
kind of second-line validation a Model Risk Office runs before a model
is approved for use and while it stays in production.

**All data is synthetic and seeded.** No real bank, customer, or
transaction data is used, and nothing here is a claim about any real
institution.

## The problem

A transaction-monitoring alert model that misses SAR-worthy activity
lets financial crime through; one that over-alerts drowns investigators
in false positives. A compliance model that flags one customer group
far more often than another is a fair-lending problem, not just a
performance problem. And a model risk office cannot defend models it
has not inventoried. This validator covers all three: outcomes,
fairness, and governance.

## What it validates

- **Champion model** (`alert_model.py`): logistic regression on scaled
  transaction features (amount, 7-day velocity, cross-border, night,
  new device, structuring proximity).
- **Challenger model**: gradient boosting classifier, benchmarked
  against the champion on the same test set.
- **Benchmark model**: base-rate predictor (overall SAR-worthy rate,
  no features).
- **Outcomes analysis** (`outcomes.py`): ROC-AUC, KS statistic,
  confusion matrix at the operating threshold, precision/recall/F1,
  decile capture, and calibration by predicted decile.
- **Threshold sensitivity** (`threshold.py`): alert volume, precision,
  recall and F1 at six candidate thresholds, plus the human-review
  burden in hours and team-days for the alert queue.
- **Ongoing monitoring** (`monitoring.py`): Population Stability Index
  (PSI) and score mean drift between the validation population and a
  later production population.
- **Fairness** (`fairness.py`): flag rate and SAR capture by customer
  group, disparate-impact ratio (four-fifths rule, 0.80), and the
  equal-opportunity (capture-rate) gap across groups.
- **Governance** (`governance.py`): a compliance model inventory with
  lifecycle stages and validation cadence by risk tier (High: 365 days,
  Medium: 730, Low: 1095), flagging overdue validation, missing owner,
  and open high-severity findings on models still in use.
- **Sensitivity & attribution** (`attribution.py`, new Dec 2026): permutation
  importance (seeded ROC-AUC drop per feature) plus one-factor sensitivity
  bumps (one standard deviation for continuous inputs, 0 -> 1 flips for
  binary flags), ranked so the report names the model's key driver and
  flags it when a single input carries over half the AUC drop.
- **Promotion gate** (`promotion.py`, new Dec 2026): the
  champion/challenger decision itself — PROMOTE, HOLD, or REJECT with
  reasons an examiner can follow. Hard stops: disparate-impact ratio
  below the four-fifths floor, or challenger AUC materially below the
  champion. Soft stops: marginal AUC loss, wide equal-opportunity
  gap, PSI population shift, poor calibration — and missing fairness
  or drift evidence is a HOLD, never a silent pass.
- **Validation report** (`report.py`): the full pack — verdict,
  outcomes, decile capture, threshold trade-off, monitoring, fairness,
  governance gaps, and findings.
- **SR 11-7 assessment** (`sr117.py`, new Nov 2026): scores the three
  SR 11-7 pillars — conceptual soundness (methodology, assumptions,
  data quality, limitations), ongoing monitoring (PSI, score drift,
  validation cadence), outcomes analysis (ROC-AUC / KS floors,
  challenger comparison) — and rolls them into one verdict.

## Run it

```bash
pip install -r requirements.txt
PYTHONPATH=. python3 run_validation.py   # prints the report, writes validation_report.txt
PYTHONPATH=. python3 -m pytest -q        # 34 tests (incl. 11 SR 11-7 tests)
```

## Results (seeded demo, 6,000 synthetic transactions)

- Champion ROC-AUC **0.787**, KS **0.467**; challenger 0.776; benchmark 0.500.
- At the operating threshold (t=0.5): precision 0.617, recall 0.146, 60 alerts.
- Top scored decile captures **33.6%** of all SAR-worthy cases.
- Best F1 (0.426) at t=0.2 with 390 alerts — the threshold trade-off
  the validator hands to the model owner, with review burden priced
  (60 alerts = 20.0 review hours, 0.53 team-days at t=0.5).
- Monitoring: PSI 0.006, score mean drift 2.9% — no material drift.
- Fairness: disparate-impact ratio 0.834 (above the 0.80 four-fifths
  line), equal-opportunity gap 0.173.
- Governance: 2 of 3 inventoried models have gaps — the AML alert model
  is overdue for validation with an open high finding while in use, and
  the fair-lending pricing model has no owner.
- Verdict: **PASS**, no material findings on the alert model itself.
- SR 11-7 assessment: **CONDITIONAL** — conceptual soundness PASS,
  outcomes analysis PASS, ongoing monitoring CONDITIONAL because the
  AML alert model is 400 days past validation against a 365-day
  High-tier cadence.

## Why this project is different from the others in the repo

`fraud-model-validation` validates a card-fraud scorer; `ccar-stress-loss-validation`
validates a loan-loss forecaster; `investment-model-governance-validator` governs
investment models. This one validates **compliance** models: AML alert triage with
SAR conversion, threshold-vs-review-burden pricing, fair-lending disparate-impact
checks, and a compliance-model inventory — the work of a Compliance Model Risk
team, not a fraud or credit-risk team.
- **Finding register** (`findings.py`, new Dec 2026): every limitation or
  control weakness from validation becomes a tracked finding with severity,
  owner, remediation recommendation and a severity-based due date
  (critical 30d / high 60d / medium 90d / low 180d). Overdue findings
  escalate to management or executive level, and a finding cannot close
  without recorded closure evidence.

- **Markets model risk** (`markets_model_risk.py`, Dec 2026): VaR-style
  exception back-testing with the Kupiec proportion-of-failures test,
  benchmarking a primary model against an alternative specification,
  one-factor input stress-testing to extreme boundaries with
  monotonicity/explosive-response flags, an ongoing monitoring plan with
  warn/breach thresholds and owner escalation, and a post-implementation
  review gate for trading algorithms (code review, strategy change log,
  independent testing, conduct attestation). 10 tests; 68 pass in total.
- **ERM risk register** (`erm_register.py`, Dec 2026): enterprise risk
  register across business units — inherent likelihood x impact,
  control effectiveness, residual score and materiality flag, metrics
  history with trend detection, remediation overdue tracking, and
  reporting consistency checks (missing owner/narrative/evidence) rolled
  into a committee summary. Synthetic data; no ESG/GHG claim. 5 tests;
  73 pass in total.
