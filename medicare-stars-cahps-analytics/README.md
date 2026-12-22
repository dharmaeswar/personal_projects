# Medicare Stars / CAHPS Analytics

End-to-end analytics for the shape of work a Medicare Stars data science
team does: quantify plan Star Ratings from quality measures, score CAHPS
member-experience survey composites, predict which members give low CAHPS
ratings, and rank the drivers that cost a plan stars — so an improvement
program works on what buys the most rating first.

Built for the **CVS Health — Senior Data Scientist, Stars CAHPS (R1044869)**
application. The methods mirror the public CMS Star Ratings shape
(numerator/denominator measure rates mapped to 1–5 stars through cut
points, weighted overall rating rounded to the nearest half star,
year-over-year improvement) at demo scale.

**Honest note:** all plans, members, measures and survey responses are
synthetic and seeded (see `stars/data.py`, seed 11). No real Medicare,
CAHPS, CMS or CVS/Aetna data is used, and nothing here is a claim about any
real plan's Star Ratings or about healthcare employment. This is a demo of
the methods, not production Stars data.

## What it does

- **Data** (`stars/data.py`) — 10 synthetic contracts with 5 HEDIS-style
  quality measures (blood pressure control, diabetes blood-sugar control,
  breast and colorectal cancer screening, diabetes medication adherence),
  5 CAHPS composites, survey response counts, and a prior-year star rating;
  plus 2,000 synthetic members with age, chronic-condition count, prior
  complaints, tenure, and a CAHPS overall rating (0–10).
- **Star Ratings** (`stars/measures.py`) — measure rates, cut-point stars
  (1–5, higher- and lower-is-better), CAHPS top-box stars, weighted overall
  rating rounded to the nearest half star, and the year-over-year
  improvement in half stars. Medication adherence carries weight 3 in the
  overall rating; each CAHPS composite carries weight 2.
- **CAHPS** (`stars/cahps.py`) — top-box scoring (single top box or
  top-2-box), composite means, survey response rate, and a documented
  case-mix adjustment that removes the expected age/health gap before
  plans are compared (coefficients stated in the module, not hidden).
- **Predictive model** (`stars/model.py`) — logistic regression from
  scratch (standard library only: standardization, gradient descent, L2)
  predicting the probability a member gives a low CAHPS rating (0–6);
  AUC by the Mann-Whitney rank method on a held-out split.
- **Drivers** (`stars/drivers.py`) — shortfall decomposition: for each
  measure and CAHPS composite, `(5 - stars) x weight` — the weighted
  stars left on the table — ranked worst first.

## DI STARS reporting governance (added Dec 10, 2026)

`stars/governance.py` adds the governance-reporting layer a Data
Intelligence (DI) Stars team runs over its reporting assets, built for the
**CVS Health — Sr. Analyst, DI STARS Reporting Governance (R1107446)**
application. Over a synthetic 8-asset inventory (dashboards, reports,
datasets, measure feeds) it tracks ownership, certification workflow state
(draft / in_review / certified / expired), lifecycle (active / deprecated /
retired) and refresh SLA, then reports compliance findings by named rule
(unowned asset, expired certification, uncertified-in-use, refresh-SLA
breach, deprecated-with-consumers), certification coverage (4 of 7 in-scope
assets), and publish blockers — consumed assets that are not certified,
owned, active and inside SLA (DI-003, DI-005, DI-008 in the seed).
Certification requires an owner and a named reviewer. All assets synthetic;
no real CVS/Aetna or CMS data, no production-tooling claim.

## Verified results

- **Tests:** 32 passed, 0 failed (`python -m pytest -q`) — 23 Stars/CAHPS tests plus 9 governance tests (Dec 10, 2026).
- **Demo** (`python3 run_demo.py`, 10 synthetic plans): overall ratings
  range 1.0–4.5 stars; weakest plan H00010 at 1.0 stars (prior year 2.5,
  improvement −1.5). Its largest shortfall is diabetes medication
  adherence at 51.0% → 1 star (shortfall 12.0), followed by Getting
  Needed Care and Getting Care Quickly at 44.2 and 42.6 top-box.
  CAHPS response rates run 28.0–38.6% across plans.
- **Low-rating risk model** (1,400 train / 600 test): held-out AUC
  **0.766**. Standardized weights point the planted way: complaints
  +1.013, chronic conditions +0.669, tenure +0.228, age +0.009.

## Run it

```bash
python3 run_demo.py
python -m pytest -q
```


## Value-based payment model analytics (added Dec 16, 2026)

`stars/payment_models.py` adds the payment-model evaluation shape of
work, built for the **UnitedHealth Group / Optum Serve (Lewin) — Health
Data Analytics Research Consultant (104680273280)** application:
synthetic claims + eligibility (400 members, 12 months, seeded),
loaded into an in-memory SQLite warehouse stand-in and queried with
standard aggregate SQL (the same shape as SAS Proc SQL; no SAS runs
here). It computes PMPM financial/trend series by program, risk-adjusted
PMPM, a difference-in-differences econometric estimate of a seeded
payment-model effect (Medicaid treated, -27.63 PMPM, -9.64% of treated
pre-period PMPM on seeded data), ROI analysis, quality/utilization
metrics with explicit denominators, a stated-assumption payment
simulation, and written specification documentation of every step.

**Honest note:** all members, claims, and dollars are synthetic. No
real Medicare/Medicaid/CMS/UHG/Optum/Lewin data, no real Medicare
payment methodology, and no healthcare-employment claim. Run:
`python run_payment_demo.py`; tests: `tests/test_payment_models.py`
(12 tests; 44 total in the project).

## HEDIS member engagement (added Dec 22, 2026)
`stars/hedis_engagement.py` models clinical gap closure for 5 HEDIS-style
measures over 2,000 synthetic members: closure probability from outreach
history, ranking by expected closures per outreach dollar, measure rates,
and projected campaign lift. Built for CVS Health Data Scientist – HEDIS
Member Engagement R1135280. Synthetic only; no real HEDIS/CVS data.
