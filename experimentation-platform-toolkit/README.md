# Experimentation Platform Toolkit

End-to-end statistical tooling for running trustworthy A/B tests at scale —
the kind of toolkit a Senior Data Scientist on an Experimentation Platform
team builds and maintains: experiment design, variance reduction, sequential
monitoring, causal-inference estimators and Bayesian ship/no-ship rules.

**Honest note:** all data is synthetic and seeded (see
`exp_platform/data_gen.py`). Ground-truth parameters are written into the
generator so every estimate can be checked against a known answer. This is
a demo of the methods, not production experiment data and not a claim of
real experimentation-platform experience at Robinhood.

## What it does

1. **Experiment design** (`exp_platform/design.py`) — per-variant sample
   size for proportion and continuous metrics (two-sample normal
   approximation), minimum detectable effect by binary search, and a
   sample-ratio-mismatch (SRM) chi-square check on the observed split.
2. **CUPED variance reduction** (`exp_platform/cuped.py`) — optimal theta
   from the pre-period covariate, adjusted metric, and the share of
   variance removed.
3. **Group-sequential monitoring** (`exp_platform/sequential.py`) —
   O'Brien-Fleming alpha-spending boundaries (Lan-DeMets) across looks, so
   peeking does not inflate the false-positive rate, plus a per-look
   stop/continue decision.
4. **Causal inference** (`exp_platform/causal.py`) — difference-in-differences
   with a Welch t-test and 95% CI; a Beta-Binomial Bayesian A/B test with
   P(B > A) and expected-loss ship rules; a T-learner uplift model
   (one linear model per arm) returning per-user uplift and the ATE.
5. **One-call report** (`exp_platform/report.py`) — `experiment_report`
   runs the design check, naive test, SRM check, CUPED, Bayesian call and
   sequential decision on one experiment and returns a plain dict.
6. **Commercial measurement** (`exp_platform/commercial.py`, added
   Nov 2026) — the measurement half of a commercial data-science role:
   a geo-holdout estimator that reads the incremental volume of a
   promotion from treated vs holdout territories (DiD plus the total
   incremental volume), and a linear channel-attribution model that
   splits fitted promotional contribution across rep visits, emails and
   samples, controlling for pre-period sales. `commercial_measurement_report`
   runs both on one synthetic HCP panel (territories, pre/post
   prescription volumes, touches by channel) and returns a plain dict.
7. **ML model measurement** (`exp_platform/model_measurement.py`, added
   Dec 2026) — the offline + online measurement half of a platform
   data-science role: champion-vs-challenger comparison on the same
   held-out scored data (AUC by Mann-Whitney ranks, log-loss, Brier,
   decile calibration, seeded bootstrap 95% CI on the AUC delta with a
   PROMOTE/HOLD verdict that refuses a win bought with worse
   calibration); metric definitions owned by name + formula; logging
   schema validation that counts missing/null fields per event; and a
   two-proportion guardrail check that blocks a ship only on a real,
   significant regression. `model_measurement_report` runs all four on
   seeded synthetic data and returns a plain dict.

8. **Multi-armed bandits** (`exp_platform/bandits.py`, added
   Dec 2026) — the adaptive-testing half of a personalization
   experimentation role: epsilon-greedy and Thompson sampling
   (Beta-Bernoulli) over Bernoulli-reward arms, plus a seeded
   simulation that reports pulls, reward and regret against the oracle
   arm. `bandit_report` runs both policies and a fixed-split uniform
   baseline on the same arms so the regret saving is measured, not
   asserted.

9. **Business-KPI definition, instrumentation and monitoring**
   (`exp_platform/kpi.py`, added Dec 2026) — the metrics half of an
   applied-research role: define a KPI once (name, formula, owner,
   guardrail flag, alert thresholds), validate the event stream it is
   computed from (missing/null counts per required field), and monitor
   its daily value against its thresholds. `kpi_monitoring_report`
   runs it on a seeded synthetic insurance quote funnel (quote
   started → completed → bound → claim): quote completion rate,
   bind rate, premium per bound policy, and claim rate as a guardrail.

## Results (seeded run — `python run_demo.py`)

- Synthetic A/B test: 20,000 users per variant, baseline 10%, true lift
  +0.8pp. Observed lift +0.77pp (z = 2.42, p = 0.016) — recovers the truth.
- SRM check: no mismatch (p = 1.000, balanced 50/50 split).
- CUPED: theta = 0.056, variance reduction 3.1% on this binary outcome
  (the pre-period covariate is only weakly correlated with a binary
  conversion), adjusted lift +0.65pp (z = 2.08).
- Bayesian: P(B > A) = 0.992, expected loss of shipping B = 0.00001 —
  a ship call under a 0.0005 loss threshold.
- Sequential (look 5 of 5): O'Brien-Fleming boundary 1.96, crossed.
- Design: 22,855 users per variant needed to detect +0.8pp at 80% power;
  MDE at the current n is 0.86pp.
- DiD panel (200 units, true effect 5.0): estimate 4.80, p < 0.0001.
- Geo-holdout promotion (40 territories, 600 HCPs, true lift 12.0 TRx
  per treated territory): estimate +11.85 TRx, p < 0.0001, total
  incremental 237 TRx across 20 treated territories — recovers the truth.
- Channel attribution on the same panel (R² = 0.90, pre-period sales
  controlled): rep visits 72.4%, samples 17.9%, emails 9.6% of fitted
  promotional contribution. True per-touch effects are rep visits 0.9,
  samples 0.5, emails 0.15 TRx; the fitted coefficients are 0.98, 0.48
  and 0.09.
- Offline model measurement (5,000 seeded scored rows, challenger truly
  better by construction): champion AUC 0.7003 (log-loss 0.6697),
  challenger AUC 0.7597 (log-loss 0.6027), AUC delta +0.0594 with
  bootstrap 95% CI [+0.0486, +0.0706] — PROMOTE challenger.
- Logging validation: 980/1,000 synthetic events valid (98%); the 20
  invalid events are all missing `user_id` (2% of events).
- Guardrail check (checkout success, 20,000 per variant): control 0.612
  vs treatment 0.611, p = 0.837 — no breach, ship is not blocked.
- Multi-armed bandits (3 arms, true rates 10% / 13% / 11%, 5,000
  rounds, seed 42): uniform split earns 580 rewards (regret 70,
  best-arm share 33.7%); epsilon-greedy earns 624 (regret 26, best-arm
  share 82.8%); Thompson sampling earns 605 (regret 45, best-arm share
  77.5%). Both adaptive policies beat the fixed split on regret.
- Business KPIs (28,000 seeded quote-funnel events, 28 days):
  quote completion 63.1% overall (control 61.5%, treatment 64.7% —
  recovers the +3pp true lift), bind rate 22.0%, premium per bound
  policy $1,448, claim rate 6.0%. Instrumentation is 100% valid (no
  missing/null fields). The claim-rate guardrail (alert above 9%)
  fires on 3 days (max daily 10.1%) — the monitor catches noisy
  guardrail days instead of hiding them; the other three KPIs stay
  inside their thresholds.

## How to run

```bash
pip install -r requirements.txt
python run_demo.py        # prints the full workflow on seeded data
python -m pytest -q       # 56 tests
```

## Layout

- `exp_platform/design.py` — sample size, MDE, SRM check
- `exp_platform/cuped.py` — CUPED adjustment
- `exp_platform/sequential.py` — O'Brien-Fleming boundaries
- `exp_platform/causal.py` — DiD, Bayesian A/B, T-learner uplift
- `exp_platform/data_gen.py` — seeded synthetic data + ground truth
- `exp_platform/report.py` — one-call `experiment_report`
- `exp_platform/commercial.py` — geo-holdout impact, channel attribution
- `exp_platform/model_measurement.py` — offline champion/challenger
  comparison, metric definitions, logging validation, guardrail checks
- `exp_platform/bandits.py` — epsilon-greedy and Thompson sampling
  bandits, seeded regret simulation
- `exp_platform/kpi.py` — KPI definitions, instrumentation validation,
  daily monitoring and breach alerts on a synthetic quote funnel
- `exp_platform/seo_analytics.py` — SEO success metrics, click-change
  decomposition, DiD readout net of an algorithm-update shock, forecast
- `tests/test_design.py`, `tests/test_platform.py`,
  `tests/test_commercial.py`, `tests/test_model_measurement.py`,
  `tests/test_bandits.py`, `tests/test_kpi.py`,
  `tests/test_seo_analytics.py`


9. **SEO analytics** (`exp_platform/seo_analytics.py`, added Dec 14, 2026
   for the eBay SEO Data Scientist role R0076343) — success metrics
   (impressions, clicks, CTR, impression-weighted position,
   click-to-order rate) on a seeded synthetic daily page-group panel;
   an exact decomposition of any click change into impressions vs CTR
   effects for root-cause work; and a difference-in-differences readout
   on log daily clicks for a page-template change, where a planted
   search-engine algorithm update cuts impressions for treated AND
   control groups a week after launch — the confounder a naive
   before/after read would blame on the launch. A trend + day-of-week
   forecast baseline reports actual-vs-expected next to the causal
   estimate. Planted truth: +12% relative CTR on treated groups, -8%
   shared impression shock; the DiD recovers the lift net of the shock.
   All data synthetic; no real eBay or search-engine data, and no claim
   of production SEO experience.

## Honest limits

- The CUPED gain here is small (3.1%) because a binary conversion is
  only weakly predictable from the pre-period activity score; on a
  continuous revenue metric with a strongly correlated pre-period value
  the same code removes far more variance (see `test_cuped_reduces_variance`).
- The Bayesian and sequential rules use the standard textbook
  assumptions (Beta(1,1) prior, equally spaced looks). The T-learner
  uses plain linear models — transparent and fast, not a tuned ML model.
- The commercial panel is synthetic HCP-shaped data (territories,
  prescription volumes, touch counts), not real claims, patient, HCP or
  sales data. Attribution is linear: it splits fitted contribution
  across channels and does not claim channels act independently, and it
  controls for pre-period sales — without that control the channel
  coefficients are unstable because baseline volumes vary far more
  across HCPs than the per-touch effects.
- The model-measurement challenger wins by construction (it sees a
  cleaner copy of the latent score); the point is the measurement
  machinery, not the model. The bootstrap CI resamples rows as if they
  were independent, and the guardrail check is a plain two-proportion
  z-test with no multiplicity correction across guardrails.
- No real user data, no live experiment, no Robinhood affiliation.

10. **A/B/N product-analytics readout** (`exp_platform/multiarm.py`, added
    Dec 19, 2026 for the Xometry Data Science Analyst II, Product Analytics
    role 5330345007) — multi-arm vs control analysis with Bonferroni
    correction across treatment arms, lift + 95% CI + relative lift per arm,
    guardrail-metric breaches that block a ship call, per-segment readouts
    (new vs returning buyers), and an explicit ship / iterate / stop
    recommendation per arm. Seeded synthetic buyer-quote demo (8,000 per arm
    pooled): treatment_b lift +2.86pp, 95% CI [1.47, 4.25]pp, p=0.00005,
    ship; treatment_a +0.16pp, iterate. Synthetic data only — no real
    Xometry or marketplace data, and no claim of production experimentation
    at Xometry. Tests: `tests/test_multiarm.py` (7 tests).
