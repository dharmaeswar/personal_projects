# Fraud & Risk Operations Analytics

The analytics a Fraud & Risk Analyst runs for Risk Operations on consumer
banking / lending fraud cases: fraud-pattern root cause, operations
performance (SLA, backlog, throughput, disputes), policy-change impact
measurement, and AI automation for the analytics function
(dashboards-as-code, alerting, and an LLM-agent-style triage assistant
behind a human-review gate).

**All data is synthetic and seeded** (`fraud_ops/data.py`, seed 25063).
No real bank, customer, or case data is used, and nothing here is a claim
about any real institution.

## What it does

- **Root-cause pattern analysis** (`fraud_ops/patterns.py`): fraud rate,
  loss and concentration by pattern, channel and product; emerging-pattern
  detection from share shifts vs a baseline window.
- **Risk Operations performance** (`fraud_ops/ops.py`): SLA attainment
  overall and by queue, backlog with aging buckets and overdue count,
  case throughput per day and per handler, dispute rate by outcome.
- **Policy-change impact** (`fraud_ops/policy.py`): pre/post comparison
  plus a difference-in-differences estimate (treated channel vs all other
  channels), with guardrails on sample size, fraud loss and dispute rate.
- **Analytics automation** (`fraud_ops/automation.py`): dashboards defined
  as code (a spec dict rendered to reviewable JSON), threshold alerting,
  and a triage assistant that scores each case from its signals and
  recommends an action. The assistant is a deterministic rule-based
  stand-in for an LLM agent: it shows the orchestration (score, reasons,
  recommended action, human-review gate) without calling any model, so
  the pipeline runs offline and reproducibly. Nothing is ever
  auto-enforced above the gate, and low-risk auto-close applies only
  below a score of 30 and $500.
- **Entity linkage / graph analysis** (`fraud_ops/linkage.py`, new Dec 3,
  2026): cases that share a synthetic device or account key — plus six
  seeded planted rings — are grouped with a union-find into linked
  components; each component reports size, fraud rate and loss, and groups
  of 4+ cases at 60%+ fraud rate are flagged as ring candidates for an
  investigator to work first. Keys are derived deterministically from the
  seeded case id, so the existing case set and every measured number below
  are unchanged.
- **Payments & commercial-abuse investigations** (`fraud_ops/commerce_abuse.py`,
  new Dec 10, 2026): seeded synthetic subscription-commerce accounts labelled
  refund fraud, synthetic identity, account misuse (seat sharing), unauthorized
  resale, subscription/trial fraud, affiliate abuse or legitimate. Per-account
  risk signals (refund ratio and amount ratio, chargebacks, device/region
  spread, identity mismatch, shared license keys, trial cycles, self-referrals)
  feed transparent weighted detection logic mapping to allow / review /
  enforce-recommended with human-readable reasons — enforcement is only a
  recommendation for a human investigator. A ranked investigation queue works
  highest score and refund exposure first, and a detection summary reports
  capture by abuse type against the legitimate false-positive rate. On 600
  seeded accounts: 87.0% overall abuse capture, 1.33% false-positive rate,
  199 accounts queued for review or enforcement recommendation.
- **Marketplace regulatory-operations analytics**
  (`fraud_ops/regulatory_ops.py`, new Dec 11, 2026): the reporting layer
  for Financial Crimes and Seller Verification operations — case and
  alert volumes by queue (seller verification, financial crimes,
  sanctions screening), review-outcome mix, alert quality (confirmed
  rate over resolved reviews, pending excluded), median time to
  resolution, and throughput per reviewer-day. Operational forecasts
  (trailing-28-day weekday means x a trend ratio clipped to
  [0.8, 1.25], backtested on a 14-day holdout) feed a staffing/capacity
  plan: required reviewers per queue-day, the gap vs staffed reviewers,
  and the projected backlog if understaffed. A SQLite SQL layer answers
  the same partner questions from one trusted table, and every metric
  ships with a documented definition and grain — the self-serve
  contract that replaces repeatable one-off data requests. On 7,074
  seeded cases over 84 days: seller verification 3,819 cases
  (45.5/day, 18.5% confirmed), financial crimes 2,324 (27.7/day, 37.4%
  confirmed), sanctions screening 931 (11.1/day, 10.4% confirmed);
  median time to resolution ~8.9 hours per queue; 14-day forecast
  1,302 cases with holdout MAPE 18–25% by queue. Run:
  `python3 -m fraud_ops.regulatory_ops`.
- **Insurance fraud intelligence** (`fraud_ops/insurance_intelligence.py`,
  new Dec 13, 2026): 4,000 seeded synthetic insurance identity cases
  labelled fraud / legitimate / ambiguous (363 ambiguous, 9.1% — edge
  cases stay visible instead of forcing a label); an ambiguous-case
  review queue ranked by premium at risk; emerging-pattern detection
  (synthetic identity share 9.7% -> 24.5%, +14.75pp after day 40);
  premium exposure and loss-avoided math; signal-separation feature-gap
  ranking for Product/Data Science; and per-channel fraud narratives.
  Run: `python3 -m fraud_ops.insurance_intelligence`.
- **Validation and quality rigor** (`fraud_ops/validation.py`): duplicate
  case ids, missing key fields, positive amounts, SLA matching the queue
  target, non-negative resolution times, valid outcomes and eras. A run
  reports every failed check instead of dropping bad records silently.

## Run it

```bash
pip install -r requirements.txt   # pytest only; the code itself is stdlib
python3 run_ops_analytics.py      # writes ops_report.json and ops_report.txt
python3 -m pytest tests -q        # 59 tests
```

## Measured results (seeded data, 2,268 cases over 90 days)

- Overall fraud rate 62.4%; fraud loss $492,882.97.
- Top pattern: card testing — $186,383.99 loss, 82.5% fraud rate, mostly
  card-not-present. Top channel: card-not-present.
- Card testing's case share fell 7.9pp after the policy change
  (32.0% -> 24.2%) — the one emerging-pattern move above the 3pp threshold.
- SLA attainment 63.8% (821 breaches of 2,268); worst queue is high-risk
  (8h target, 15.6% attainment) vs disputes at 94.4%.
- Throughput 25.2 cases/day, 2.1 per handler/day across 12 analysts.
- Backlog 48 open cases, 12 overdue, as of the last case date.
- Dispute rate 11.5%; legitimate cases dispute at a higher rate than
  confirmed-fraud cases, as expected.
- Policy change (step-up auth on high-risk card-not-present, day 45):
  overall fraud rate -5.35pp, fraud loss -$21,546.21; DiD estimate -0.256
  (treated CNP -21.2pp vs control +4.4pp). Note the control drifted up
  4.4pp on sampling noise, so the DiD slightly overstates the effect
  versus the treated-only change; both numbers are reported.
- Triage scored all 2,268 cases: 1,917 need human review, 351 qualify
  for low-risk auto-close, 28 route to a senior analyst.
- 2 alerts fired: SLA attainment below 0.85 (critical) and fraud rate
  above 0.55 (warning). All 6 validation checks pass; 3/3 policy
  guardrails pass.
- Entity linkage: 424 of 2,268 cases are linked in 182 multi-case
  components; largest component 12 cases. 7 ring candidates (4+ cases,
  60%+ fraud): 36 cases, $10,201.00 fraud loss. Largest ring: 10 cases,
  8 confirmed fraud (80%), $3,703.46 loss, card testing and account
  takeover patterns.

## Why this is a separate project

The sibling project `fraud-model-validation` validates fraud *models*
(outcomes analysis, calibration, monitoring, fairness). This project
covers the *operations* side of the same domain: what Risk Operations
does with the cases — queue performance, policy measurement, dashboards,
alerting and triage. Different problem statement, different code.
