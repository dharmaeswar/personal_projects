# Marketing Mix, Attribution & Geo-Experiment

End-to-end measurement of marketing effectiveness for a B2B SaaS business:
a marketing mix model (MMM), multi-touch attribution, and a geo holdout
experiment — the three methods in Figma's Data Scientist, Marketing posting.

**Honest note:** all data is synthetic and seeded (see `mmm_geo/data_gen.py`).
This is a demo built to show the methods, not production marketing data and
not a claim of real marketing experience. Ground-truth parameters are written
into the generator so every estimate can be checked against a known answer.

## What it does

1. **Marketing mix model** (`mmm_geo/mmm.py`) — 104 weeks of spend across
   paid search, paid social, display, video and email. Each channel's spend
   goes through geometric adstock (carryover, θ = 0.5) and Hill saturation,
   then a standardised Ridge regression on sales with seasonality, holiday
   and promo controls. The last 12 weeks are held out for validation.
   Output: per-channel coefficients, incremental sales, ROI, share of
   incremental sales, and a budget-reallocation idea.
2. **Multi-touch attribution** (`mmm_geo/attribution.py`) — 20,000 synthetic
   user journeys with independent per-channel touch inclusion. Four rules on
   the same journeys: last-touch, first-touch, position-based (40/20/40)
   and exact Shapley values from simulated coalition conversion rates.
3. **Geo holdout experiment** (`mmm_geo/geo_experiment.py`) — paid social is
   paused in 10 treated DMAs for 8 weeks against 30 control DMAs.
   Difference-in-differences plus a CUPED-adjusted estimate, Welch's t-test,
   95% confidence intervals, and a keep-running / inconclusive call.
4. **Model monitoring** (`mmm_geo/monitoring.py`, added Nov 27, 2026) — the
   production half of the work: new weeks are checked for distribution
   shift (standardised mean shift + Welch's t-test per spend channel,
   seasonality and sales) and for prediction drift (new-week MAPE vs the
   holdout baseline). Verdict is OK / WATCH / RETRAIN. Features are built
   on the full series so adstock carryover is not silently reset.
5. **Lead scoring** (`mmm_geo/lead_scoring.py`, added Nov 28, 2026) — the
   GTM production-model half: a logistic-regression scorer over 2,000
   synthetic inbound leads (channel, engagement signals, trial/demo,
   enrichment completeness, company size), a calibration check of
   predicted vs observed MQL rate by score band, MQL tier bands (hot /
   warm / cold) with routing rules — competitor domains excluded, leads
   below the enrichment floor sent to nurture, demo requests fast-tracked
   to hot — and expected lead value (score × deal size by size band).

6. **Paid-media budget pacing & payback** (`mmm_geo/budget_pacing.py`,
   added Dec 2, 2026 for the Coinbase Marketing Insights Analyst
   posting) — the budget-ownership half: a flat quarterly plan per
   channel (mean weekly spend × 13 weeks) checked against actuals, a
   pacing snapshot at any week (spend-to-date vs pro-rated plan,
   projected quarter-end spend), payback curves for a $1k spend pulse
   (marginal sales from the fitted MMM coefficient through the Hill
   curve at the channel's current spend level, valued at an explicit
   $1,500 per incremental sale), and an attribution-lag check that
   estimates the reporting lag by cross-correlating first differences
   of modelled vs platform-reported conversions and flags weeks where
   the two diverge by more than 15%.

7. **User lifecycle, LTV & CAC payback** (`mmm_geo/lifecycle.py`,
   added Dec 9, 2026 for the Notion Data Scientist, Growth Marketing
   posting) — the lifecycle half: 4,000 synthetic users in 8 weekly
   signup cohorts, cohort retention curves overall and split by
   week-0 activation, engagement predictors (activation and first-week
   depth) for week-8 retention, cumulative LTV per acquired user by
   week since signup with per-cohort LTV, and the CAC payback week at
   a given CAC.

## Results (seeded run — `python run_analysis.py`)

- MMM: R² (train) 0.993; holdout MAPE 0.5% (last 12 weeks). Total
  incremental sales over 104 weeks: 36,705. Fitted coefficients recover the
  known truth closely (paid search 2.93 vs true 2.6; email 2.58 vs true 3.1;
  paid social 1.74 vs true 1.9; video 1.18 vs true 1.4; display 1.13 vs
  true 0.9).
- ROI: email 2.06 and paid search 2.04 are the most efficient; display 0.84
  is the least. Moving 10% of display spend ($461.6k) to email is expected
  to add ~561 incremental sales under the fitted model.
- Attribution: last-touch gives paid search 30.9%; Shapley gives it 38.5%
  and credits the assisting channels more (email 14.3% vs 11.8% last-touch;
  organic search 13.8% vs 12.2%). Display is small under every rule
  (Shapley 4.3%) — consistent with the MMM, where it has the lowest ROI.
- Geo holdout: pausing paid social cost 47.4 signups/DMA/week (DiD, 95% CI
  −58.0 to −36.9, p < 0.0001); CUPED-adjusted −52.1 (95% CI −97.8 to −6.4,
  p = 0.044). True lift in the simulation is 45.0 — both estimators recover
  it. Recommendation: KEEP RUNNING paid social; the pause cost real
  incremental signups.
- User lifecycle (4,000 users, 8 weekly cohorts, 26 weeks): week-8
  retention 32.7% overall — 52.3% for users who activated in week 0 vs
  8.3% for users who never activated; users active 4+ days in week 0
  retain at 51.5% by week 8 vs 23.9% for shallow week-0 users. 12-week
  LTV per acquired user $162.90; 26-week LTV $222.94. A $150 CAC pays
  back in week 10.
- Model monitoring (holdout weeks as new production weeks): verdict WATCH —
  new-week MAPE 0.5%, identical to the holdout baseline (ratio 1.0x), so
  prediction error has not drifted; but 5 of 7 series are flagged for
  distribution shift, driven by seasonality (10.13 → −77.66) and the
  spend mix moving with it (paid search 83.61 → 50.2, video 48.12 → 64.57).
  That is the seasonal pattern in the generator, not a broken model — the
  honest read is to watch the next weeks and retrain if the error follows.
- Lead scoring: 2,000 synthetic inbound leads, observed MQL rate 38.6%;
  logistic scorer ROC-AUC 0.755 (5-fold CV). Calibration is close in every
  band (e.g. top band: predicted 0.87 vs observed 0.84, n=153). MQL tiers:
  hot 425, warm 454, cold 942, nurture 112 (enrichment below the floor),
  excluded 67 (competitor domains). Expected pipeline value of the scored
  leads: $34,448,142 (mean $17,224 per lead).
- Budget pacing & payback: 40 channel-quarters, 16 OVER plan by >10%
  and 17 UNDER plan by >10% (the flat plan against a 26-week spend
  cycle — the point is the pacing method, not the plan). Pacing at the
  last week: 2 channels AHEAD, 2 BEHIND. Payback of a $1k pulse at
  $1,500 per incremental sale: email pays back in week 3 ($1,310 of
  value over 12 weeks), paid search in week 4 ($1,139); paid social
  ($722), display ($495) and video ($495) do not pay back in 12 weeks
  at that value — the reallocation case is email and paid search first.
- Attribution lag: reported conversions simulated 2 weeks late with
  5% noise; the check recovers the 2-week lag (first-difference
  correlation 0.474, the clear argmax), mean absolute gap 4.7%, 3 of
  104 weeks flagged for >15% divergence.

## How to run

```bash
pip install -r requirements.txt
python run_analysis.py   # writes output/report.md and two charts
python -m pytest -q      # 40 tests
```

8. **Customer segmentation & predictive classification**
   (`mmm_geo/segmentation.py`, added Dec 11, 2026 for Deloitte's AI and
   Data Science Engineer II posting, req 354500) — EDA on 4,000 synthetic
   customers (25.6% conversion; sessions the strongest signal, recency gap
   negative), log1p + standardisation feature transformation, K-means
   clustering (k=4) recovering the four planted segments at 0.948 mean
   purity with segment conversion rates from 1.5% to 57.5%, and a
   stratified-sampling train/test split comparing logistic regression
   (held-out AUC 0.826) against gradient-boosted trees (0.796) for
   conversion prediction. Conversion is generated from a known logistic
   rule, so both models are checked against a known answer.

## Layout

- `mmm_geo/data_gen.py` — seeded synthetic data + documented ground truth
- `mmm_geo/mmm.py` — adstock, Hill saturation, Ridge MMM, reallocation
- `mmm_geo/attribution.py` — last/first/position-based + exact Shapley
- `mmm_geo/geo_experiment.py` — DiD + CUPED geo holdout analysis
- `mmm_geo/monitoring.py` — distribution-shift + prediction-drift monitoring, OK / WATCH / RETRAIN
- `mmm_geo/budget_pacing.py` — quarterly budget vs actuals, weekly pacing, payback curves, attribution-lag check
- `mmm_geo/lead_scoring.py` — logistic lead scorer, calibration, MQL tiers, lead value
- `mmm_geo/segmentation.py` — EDA, feature transformation, K-means segmentation, logistic vs boosted-tree classification
- `mmm_geo/report.py` — runs everything, writes `output/report.md`
- `data/` — generated CSVs (weekly mix, geo panel, journeys)
- `output/` — `report.md`, `mmm_contributions.png`, `geo_holdout.png`
- `tests/test_mmm_geo.py` — 13 tests, all passing
- `tests/test_monitoring.py` — 9 tests, all passing
- `tests/test_budget_pacing.py` — 9 tests, all passing
- `tests/test_lead_scoring.py` — 9 tests, all passing
- `tests/test_segmentation.py` — 6 tests, all passing (54 total in suite)

## Methods notes

- Features are standardised before Ridge: raw features live on very
  different scales, and unscaled Ridge shrinks them unevenly and can flip
  small-channel coefficients (caught by the tests during development).
- Attribution journeys use independent per-channel inclusion, not a fixed
  touch count, so a weak channel cannot displace a strong one and Shapley
  values stay non-negative.
- The CUPED interval is wider than the DiD interval here because the
  pre-period DMA means are noisy predictors; both are reported so the
  uncertainty is visible instead of hidden.

9. **Paid-marketing ROAS measurement pipeline**
   (`mmm_geo/roas_measurement.py`, added Dec 12, 2026 for Uber's Software
   Engineer II, Paid Marketing posting, req 305740) — the production
   measurement half: seeded daily spend/revenue rows by line of business
   and channel (14 days x 3 x 3) pass a data-quality gate (schema, ranges,
   duplicate keys, zero-spend revenue), aggregate into ROAS per line of
   business and channel, and apply self-serve incrementality scalars per
   channel (incremental ROAS = ROAS x scalar, scalars validated to
   [0, 1]). Includes a backfill plan (missing date partitions), spend/
   revenue reconciliation back to raw rows, a governed metric registry
   (semantic layer: roas / incremental_roas / spend defined once by name,
   ungoverned metric queries refused), and a release gate that blocks a
   measurement change moving any ROAS more than 5%. It mirrors the shape
   of a PySpark batch job (partition by date, dedupe on key, aggregate,
   reconcile) in plain Python; no Spark cluster or real marketing data
   is claimed. 13 tests in `tests/test_roas_measurement.py` (67 total).

10. **Behavioral marketing analytics & customer insights**
    (`mmm_geo/behavioral_insights.py`, added Dec 15, 2026 for Thermo Fisher
    Scientific's Data Scientist III, Behavioral Marketing Analytics &
    Customer Insights posting, R-01359096) — ETL quality gate over 6,000
    seeded synthetic lab-customer behavior records (schema/range/duplicate
    checks, bad rows quarantined with reasons), behavioral segment table
    with Wilson intervals (quote-ready converts 37.1%, n=1,491, vs dormant
    1.8%, n=1,173), a scikit-learn logistic conversion-propensity model
    (held-out AUC 0.746, top-decile lift 2.1x, calibration by score band),
    a randomized personalized-content experiment (8,000 customers, planted
    +4pp lift recovered at +4.6pp, p<0.001, SHIP), partition-style weekly
    channel aggregates reconciled to source (dashboard-ready tables for
    Power BI/Tableau), and plain-language stakeholder lines built only
    from computed results. Aggregation mirrors the shape of a
    Spark/Databricks batch job in pandas; no cluster run or real
    life-sciences marketing data is claimed. 7 tests in
    `tests/test_behavioral_insights.py` (74 total in suite).

11. **Independent marketing-model validation** (`mmm_geo/validation.py`,
    added Dec 18, 2026 for U.S. Bank Quantitative Model Validation Analyst -
    Marketing, req 2026-0038595) — MRM-style effective challenge on synthetic
    data: input-data quality gate (missing columns, nulls, negatives),
    benchmark/back-test outcomes (bias, MAPE vs benchmark, 10% hit rate),
    sensitivity sign checks, and a PASS / CONDITIONAL / FAIL verdict with
    plain findings. 6 tests in `tests/test_validation.py` (80 total).

12. **CRM creative-optimization bandit & offline evaluation**
    (`mmm_geo/crm_creative_bandit.py`, added Dec 19, 2026 for Uber's Sr
    Applied Scientist, Marketing Applied Science posting, req 306174) —
    content-user matching, timing and personalization as a decisioning
    problem: four synthetic user segments each respond best to a different
    creative variant (planted segment x creative conversion matrix), and a
    per-segment Thompson-sampling (Beta-Bernoulli) bandit learns which
    creative to send to whom over 20,000 seeded sends. It converts at
    9.80% vs 7.05% for uniform-random creative and 8.25% for one
    global-best creative sent to everyone, with cumulative oracle regret
    173 vs 720 (uniform); it recovers the planted winner for 3 of 4
    segments (high-value is the close call: personalized content 9% true
    vs social proof 10%). Logged uniform-policy decisions carry
    propensities, so the oracle policy is also scored offline before any
    online test: IPS 0.103 and SNIPS 0.106 vs the true oracle value
    0.108, effective sample size 4,854 of 20,000. A planted send-time
    effect (best slot vs random slot) is worth +36.8% relative conversion.
    A deterministic guardrail gate screens LLM-style generated copy before
    it can become a bandit arm — personalisation token required, banned
    pressure phrases rejected, and any percentage claim must match an
    approved offer, so an invented "50% off" is refused; it is rules, not
    an LLM judge. All data synthetic and seeded; no real Uber, CRM or user
    data, no production bandit/RL system, and no marketing-optimization
    experience at scale is claimed. 9 tests in
    `tests/test_crm_creative_bandit.py` (89 total in suite).
