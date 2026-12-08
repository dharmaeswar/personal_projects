# Employee Experience Science

Statistical analysis of employee experience: which groups of employees
have a measurably worse experience, and by how much — with the
statistics to back every claim. Built for a People Experience and
Technology (PXT) Central Science style problem: translate a business
question ("where are the experience defects?") into a rigorous
quantitative framework, test it, and communicate the result.

All data is synthetic (1,200 employees, fixed seed) and all statistics
are implemented from scratch in the standard library — no SciPy.

## The problem

A company with 1M+ employees cannot fix every complaint. It needs to
know which segments (shift, overtime, manager tenure, schedule
stability, tenure) are *significantly* worse, how large the gap is, and
whether those employees also leave at higher rates — before spending
money on a fix.

## What it does

1. **Generates** a deterministic synthetic workforce (`experience_science/data.py`):
   organisation, shift, tenure, manager tenure, weekly overtime,
   monthly schedule changes, experience and wellbeing scores (1–5),
   an attrition flag, and one open-ended feedback comment with a known
   true theme. Effects are planted on purpose (night shift, overtime,
   new managers, unstable schedules) so the analysis is checkable.
2. **Finds experience defects** (`experience_science/defects.py`):
   five pre-registered segment comparisons on experience score with
   Welch's t-test, bootstrap 95% confidence intervals, Cohen's d, and
   a chi-square test on attrition rates — with a Bonferroni correction
   across all five comparisons.
3. **Benchmarks feedback-theme classification** (`experience_science/feedback.py`):
   a transparent keyword classifier for open-ended comments, scored
   against true themes with per-theme precision/recall/F1 and macro F1.
   This is the baseline a GenAI feedback summariser must beat.
4. **Writes a plain-language report** (`experience_science/report.py`)
   that a non-technical audience can act on.
5. **Forecasts workforce needs** (`experience_science/forecast.py`,
   added Nov 2026 for a workforce-planning data-science role): a
   logistic-regression attrition-risk model on overtime, shift,
   schedule churn, manager tenure, tenure and experience score, scored
   on a held-out split (AUC, Brier vs base rate, quintile calibration);
   plus a 12-month monthly attrition history simulated from each org's
   observed annual attrition rate with a seasonal pattern, a trend
   forecast with 95% prediction intervals, and a backtest that fits on
   months 1–9 and scores months 10–12 before the forecast is trusted.
7. **Survival analysis** (`experience_science/survival.py`, added Dec 2026
   for a People Analytics data-science role): Kaplan-Meier retention
   curves and log-rank tests on time-to-attrition — the survival method
   in the job description, next to the segmentation, regression and
   time-series methods above. Time under observation is tenure; the
   attrition flag is the event; employees still employed are
   right-censored at their tenure (assumption stated in the module).
   Night shift and heavy overtime both leave significantly sooner;
   a new manager does not move retention once the test is run.
8. **Builds the governed People data layer** (`experience_science/people_data_layer.py`, added Dec 2026 for a People
   Analytics data-solutions role): synthetic Workday-like roster and Greenhouse-like recruiting sources are staged,
   cleaned and modelled in SQL (dbt shape: staging → `dim_employee` → `fct_headcount_monthly` /
   `fct_attrition_monthly` / `fct_hiring_funnel` → `mart_people_metrics`) with one governed metric definition per
   metric (headcount, attrition rate, offer-accept rate, time to fill, time to hire, applications per requisition),
   10 data-quality checks that run on the raw sources so bad rows are never silently dropped, and dashboard-ready
   monthly aggregates (headcount and attrition by org, hiring funnel) written as JSON for a Hex dashboard to read.
9. **Scores the workforce against annual targets** (`experience_science/scorecard.py`, added Dec 2026
   for a People Analytics business-analytics role): five metrics with one target each (attrition ≤8%, experience
   ≥3.60, wellbeing ≥3.70, overtime >10h share ≤15%, 4+ schedule changes share ≤10%), a Green/Amber/Red rule
   (Amber within 10% of target, Red beyond it), a per-organisation table, and a quarterly interpretation
   (Q4 vs Q3) in plain language. Quarters are seeded random slices of the cross-sectional snapshot, used to
   exercise the scorecard machinery; with real quarterly snapshots the same code compares actual quarters.
   Writes `scorecard_report.txt` and `scorecard.json` for a Workforce Intelligence dashboard to read.

## Run it

```bash
pip install -r requirements.txt
python run_analysis.py        # prints the report, writes experience_report.txt
python run_data_layer.py      # builds the People data layer, writes people_data_layer_report.txt and people_dashboard.json
python run_survival.py        # survival analysis, writes survival_report.txt
python run_scorecard.py       # workforce scorecard, writes scorecard_report.txt and scorecard.json
python -m pytest -q           # 47 tests
```

## What the data shows (1,200 synthetic employees, seed fixed)

| Segment | Experience gap | Attrition |
| --- | --- | --- |
| Night vs Day shift | −0.56 points (Cohen's d −0.89) | 16.8% vs 9.3% |
| Overtime >10h vs ≤10h | −0.54 points (Cohen's d −0.82) | 22.8% vs 9.7% |
| New manager (<1y) vs experienced | −0.38 points (Cohen's d −0.56) | 13.3% vs 11.3% |
| 4+ schedule changes vs fewer | −0.26 points (Cohen's d −0.39) | 19.6% vs 10.3% |

Exact numbers are in `experience_report.txt` after a run; every
confirmed defect survives the Bonferroni correction (4 of 5 segments
tested; short tenure shows no real gap). The feedback classifier
scores accuracy 0.882 and macro F1 0.931 on the six themes
(workload, schedule, manager, pay, growth, tools) — vague comments
with no theme keywords are its misses, which is exactly the gap a
GenAI summariser would need to close.

## Workforce-planning forecasts (12-month simulated history, seed fixed)

- Attrition-risk model, held-out n=240: AUC 0.724, Brier 0.1317 vs
  base-rate 0.1431 (base attrition rate 10.2%). Strongest drivers:
  experience score −0.714, overtime +0.230 standardised coefficients.
- Calibration is honest about its limit: the top risk quintile is
  under-predicted (predicted 0.206 vs observed 0.375) — attrition jumps
  at low experience scores, a threshold effect a linear logit only
  partly captures. Schedule churn's effect is mediated through the
  experience score, not direct.
- Headcount forecast backtest (fit months 1–9, scored 10–12): MAPE
  32.0%, 95% interval coverage 100% (3 of 3 months inside). Next
  quarter forecast: ~9, ~9 and ~8 attritions per month, each with a
  wide 95% interval (±7) — small monthly counts are noisy, and the
  intervals say so.

## People data layer (Jan 2025 – Nov 2026, seed fixed)

- Sources: 454 employees, 60 requisitions, 879 applications, 88 offers, 54 hires.
- Data-quality checks: 10/10 passed (uniqueness, completeness, no future hire dates, termination after hire,
  applications/offers/hires all join back to their parent records, requisitions close after they open).
- Headcount grew 382 → 399 across Jun–Nov 2026; monthly attrition 0.0–0.5% in those months.
- Time to fill (filled requisitions): 56.6 days on average. Time to hire (application to start): 39.0 days.
- Applications per requisition: 14.7. Offer-accept rate: 58.4% on average across months with offers.
- Exact monthly numbers are in `people_data_layer_report.txt` after a run; dashboard aggregates are in
  `people_dashboard.json`.

## Survival (time-to-attrition, 1,200 synthetic employees, seed fixed)

- Night vs Day shift: 1-year retention 98.5% vs 99.4% (59/352 vs 79/848 left); log-rank chi2=15.961, p=0.0001 — significant.
- Overtime >10h vs ≤10h: 1-year retention 98.7% vs 99.2% (37/162 vs 101/1038 left); log-rank chi2=20.532, p<0.0001 — significant.
- New manager (<1y) vs experienced: 1-year retention 99.1% vs 99.1% (15/113 vs 123/1087 left); log-rank chi2=0.561, p=0.4539 — not significant.
- Medians sit in the thin tail (few employees observed past 11 years of tenure), so they are indicative only; the 1-year retention
  figures and log-rank tests are the reliable read. Full numbers are in `survival_report.txt` after a run.

## Workforce scorecard (annual targets, 1,200 synthetic employees, seed fixed)

- Attrition rate 11.5% vs target at most 8.0% — Red. Share with 4+ schedule changes a month 13.2% vs target at most 10.0% — Red.
- Mean experience 3.49 vs target at least 3.60 — Amber. Mean wellbeing 3.80 vs target at least 3.70 — Green.
- Share working >10 overtime hours a week 13.5% vs target at most 15.0% — Green. Annual review: 2 Red, 1 Amber of 5 metrics.
- Quarterly interpretation (Q4 vs Q3): attrition worsened (10.0% vs 8.7%); experience, wellbeing, overtime share and
  schedule-instability share all improved. Highest attrition is Delivery at 13.0% — check it against the
  experience-defect findings before setting its target. Quarters are seeded slices of one snapshot, not real trends;
  full numbers are in `scorecard_report.txt` and `scorecard.json` after a run.

## Limits

Synthetic data, planted effects, and a rule-based classifier baseline —
this is a local analysis pipeline, not production HR data and not a
claim about any real workforce. No employee data is used. The monthly
attrition history is simulated from the observed annual rate (divided
by 12) at steady headcount with replacement hiring, so its absolute
counts are illustrative; what the backtest validates is the
forecasting method, not a real headcount plan.
