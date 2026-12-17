# Customer Success Health, Churn & Experimentation

End-to-end customer-success data science for a QuickBooks-style SMB platform:
a customer health score, churn and expansion propensity models, a next-best-action
ranker, KPI definitions, and causal evaluation of two investments — a
randomized onboarding intervention and a non-randomized coverage rollout.
Built for Intuit's Senior Data Scientist, Customer Success posting (Job 25135).

**Honest note:** all data is synthetic and seeded (see `customer_success/data.py`).
This is a demo built to show the methods, not production customer data and not
a claim of real Intuit experience. Both treatment effects are planted with a
known size so every estimate can be checked against the truth.

## What it does

1. **Health scoring** (`customer_success/health.py`) — one 0–100 score per
   customer from adoption (30%), engagement (25%), support load (20%), tenure
   (15%) and advocacy (10%), banded Healthy ≥ 70 / Watch 50–69 / At-Risk < 50.
   The score earns its keep: retention is 76% for Healthy, 54% for Watch and
   34% for At-Risk customers.
2. **Propensity models** (`customer_success/propensity.py`) — logistic
   regression from scratch (standard library only: standardization, gradient
   descent, L2) for churn and for expansion, judged on held-out customers:
   churn AUC 0.718, expansion AUC 0.711.
3. **Onboarding A/B test** (`customer_success/experiments.py`) — randomized
   guided-setup intervention: time-to-value falls 5.4 days (9.0 vs 14.4,
   p < 0.001) and retention rises 7.4 points (63.7% vs 56.3%, p = 0.0002).
   An SRM chi-square check passes (p = 0.25), and a CUPED adjustment with a
   single pooled theta correctly finds no effect on post-period usage
   (p = 0.66) — the intervention moves time-to-value, not usage.
4. **Coverage investment, causally** — the rollout went mostly to larger
   firms, so a naive treated-vs-control comparison is confounded. Two
   estimators that handle non-random assignment agree: difference-in-differences
   on usage gives +0.077 and a synthetic control (plan-segment donors, weights
   0.33/0.32/0.34, pre-period RMSE 0.009) gives +0.078, against the planted
   +0.08. The ship call is backed by the method, not by the raw gap.
5. **Next best action** (`customer_success/next_best_action.py`) — one ranked
   action per customer from health band + propensities: onboarding concierge
   for slow time-to-value, training for low adoption, coverage review for
   ticket-heavy Watch/At-Risk accounts, save plays for high churn propensity,
   expansion consults only for Healthy customers with headroom.
6. **KPIs as code** (`customer_success/kpis.py`) — one definition per metric
   (time-to-value, adoption, health mix, retention, expansion, tickets, NPS)
   computed from the same customers, so a leadership review reads the number
   the pipeline produced.

## Added for the Southern Company Customer Analytics Data Scientist role (Nov 29, 2026)

The same customer-behaviour, program-performance and satisfaction questions,
now delivered the way a Customer Analytics team consumes them:

7. **Databricks-style medallion pipeline** (`customer_success/databricks_pipeline.py`) —
   bronze validation (bad rows rejected with a reason, never silently dropped;
   2,400 clean / 0 rejected on the seeded data), silver enrichment (adoption
   rate, usage lift, tickets per seat, health band), and gold tables a team
   reads directly: `health_mix`, `program_performance` (both programs with
   treated/control retention and lift), `satisfaction_by_band` (mean NPS and
   tickets per band), and `churn_features` (the exact training table the
   propensity models use). The stage functions are engine-agnostic: on
   Databricks the rows are Spark DataFrames and `to_spark` registers the gold
   tables; without PySpark the same code runs on the built-in local engine
   and says so — the seeded demo runs locally, and no Databricks run is claimed.
   Gold tables are also written as CSVs to `outputs/`.
8. **Dashboard** (`customer_success/dashboard.py`) — one self-contained HTML
   file (`outputs/dashboard.html`, no external assets) combining KPIs, health
   mix, satisfaction by band, model performance, program performance and
   next-best-action counts (expansion consult 805, coverage review 494,
   self-serve nudge 413, save offer 400, training 285, onboarding concierge 3).
9. **Insight narratives + GenAI handoff** (`customer_success/narrative.py`) —
   deterministic plain-language sentences built only from computed results
   (e.g. "401 customers sit in the At-Risk band, where retention is 34.2%
   versus 76.0% for Healthy customers"), plus `outputs/findings.json`, the
   structured handoff for a GenAI assistant. No LLM is called here; the
   prompt to use with the JSON is:
   > "Draft a one-page stakeholder summary from these computed findings only.
   > Do not add numbers that are not in the JSON. Flag any finding whose
   > sample is small or whose effect is not statistically significant."
   Satisfaction finding the narrative surfaces: mean NPS 7.15 (Healthy) vs
   3.82 (At-Risk), mean tickets 1.59 vs 3.59 — support load is the clearest
   satisfaction signal in the data.

## Added for the Oscar Health Senior Data Scientist, Oswell role (Dec 3, 2026)

The same member-experience questions a health-plan Data Science team asks:
how fast members reach a first key action in the app, how much they use the
digital tools, and how they rate the experience — evaluated with the same
experimentation machinery as the onboarding test above.

10. **Member digital-experience experiment** (`customer_success/member_experience.py`) —
    2,000 seeded synthetic members, randomized 50/50 to a guided digital
    onboarding plus AI-assistant experience vs the standard app. The read-out
    (`evaluate_member_experiment`) checks the split for sample-ratio mismatch,
    runs Welch t-tests on the primary metric (days to first key action) and
    on 30-day sessions and experience score, and re-estimates sessions with a
    CUPED adjustment on pre-period sessions (one pooled theta, so the arm
    means are not shifted). Seeded run: SRM p = 0.62 (no mismatch);
    time-to-first-action 4.1 vs 7.6 days (diff −3.4, p < 0.001, planted −4);
    30-day sessions 15.2 vs 13.7 (diff +1.5, p < 0.001, planted +1.5;
    CUPED theta 0.39, adjusted diff +1.5); experience score 75.3 vs 71.9
    (diff +3.4, p < 0.001, planted +4). Recommendation: SHIP.
    All member data is synthetic and seeded; nothing here is real member data.

## Added for the Farmers Insurance Data Scientist role (Dec 4, 2026)

The consumer-analytics questions a personal-lines insurer's Data Science
team asks: which leads convert, what each acquisition channel costs, and
which leads deserve limited agent follow-up first — answered with the same
from-scratch logistic regression as the retention models above.

11. **Lead optimization** (`customer_success/lead_optimization.py`) —
    3,000 seeded synthetic leads across Agent / Direct / Digital / Referral
    channels, each with a quoted annual premium, prior claims, tenure with
    the prior carrier, digital engagement and agent follow-ups. Conversion is
    planted with a known logistic (channel lift, engagement, follow-ups,
    prior claims), so the model is checked against the truth. Seeded run:
    conversion model held-out AUC 0.697, log-loss 0.603, accuracy 0.664
    (750 held-out leads). Channel economics: Agent converts 44.4% at
    $191.43 cost per acquisition; Referral 46.0% at $130.48; Direct 35.6%
    at $112.28; Digital 28.1% at $88.95 — the cheapest channel is not the
    most valuable, with expected value per lead highest for Referral
    ($1,066.62) and Agent ($920.13). Prioritizing by expected value, the
    top 300 leads for agent follow-up capture 14.4% of expected conversions
    (vs 10% for a random 300) with $542,079 expected premium for $20,145
    of follow-up cost. All lead data is synthetic and seeded; channel costs
    are demo assumptions, not real Farmers figures, and nothing here is a
    claim about any real book of business.

## Added for the Lowe's Analyst, Customer Analytics role (Dec 6, 2026)

The customer-behaviour questions a Customer Analytics team asks — who the
customers are, what drives their behaviour, and which segments to act on —
answered with the supervised and unsupervised classification models the
posting names, plus a descriptive driver model and a segment summary a team
can put in an executive brief:

12. **Customer segmentation** (`customer_success/segmentation.py`) —
    k-means (from scratch, standard library only: k-means++ seeding, Lloyd
    iterations, empty clusters re-seeded) over adoption, logins, tickets,
    NPS, tenure and time-to-value, k = 4, with a per-segment profile (size,
    share, retention and churn rate, mean NPS, mean adoption, logins,
    tickets, time-to-value) and data-driven names assigned by retention
    rank: Loyal core, Steady base, Watch list, At-risk. Seeded run: Loyal
    core 608 customers, 75.7% retention, mean NPS 7.86; At-risk 508
    customers, 32.9% retention, mean NPS 3.66, mean tickets 3.49.
13. **Decision tree** (same module, from scratch: Gini splits, depth
    capped at 3, minimum leaf 50) predicting churn from the same six
    features, with feature importance as total Gini gain. Seeded run:
    tickets_90d carries 0.73 of the importance, features_adopted 0.13,
    time-to-value 0.12 — support load is the clearest churn driver in the
    data, matching the satisfaction finding in the narrative section.
14. **Descriptive OLS drivers of NPS** (same module, normal equations with
    Gaussian elimination) — standardised coefficients so drivers on
    different scales are comparable. Seeded run: R² 0.34; features_adopted
    +0.42 and weekly_logins +0.18 are the positive drivers, tickets_90d
    −0.06 and time-to-value −0.06 the drags. NPS itself is excluded from
    the driver features so it cannot leak into its own explanation.

## Added for the Caterpillar Data Scientist II role (Dec 8, 2026)

The same customer-behaviour questions, now answered from what customers
actually say — the NLP / text-analysis and semantic-data work the
Customer Analytics and Applied AI team does on customer and dealer data:

8. **Feedback text analysis** (`customer_success/text_feedback.py`) —
   seeded synthetic support-ticket notes, survey comments and dealer call
   notes for the same 2,400 customers (1,080 comments). A keyword lexicon
   tags each comment with a business theme — onboarding, support,
   reliability, pricing, features, training — where multi-word phrases
   win over single words ("first invoice" is onboarding, not pricing),
   and a lexicon sentiment score in [-1, 1] scores each comment.
9. **Text signals that predict churn** — per theme, the churn rate of
   customers who mention it vs those who do not: reliability 0.495 vs
   0.392, features 0.469 vs 0.395, pricing 0.430 vs 0.398, so the team
   sees which topics to fix first. Mean sentiment by health band:
   Healthy +0.503, Watch +0.281, At-Risk −0.049.
10. **Text features for the churn table** (`text_features_for`) — one
    0/1 flag per theme plus mean comment sentiment per customer, keyed to
    drop straight into the propensity models' training table.

## Added for the OpenArt Data Scientist (B2B) role (Dec 17, 2026)

B2B growth measurement on 3,000 seeded synthetic accounts (planted
conversion/retention signals; not real OpenArt data):

15. **PQL scoring** (`customer_success/b2b_growth.py`) — logistic model on
    active seats, usage per seat, team invites and firmographic fit.
    Held-out AUC 0.740, log-loss 0.559 (750 accounts); 5-bin calibration
    tracks observed conversion (top bin predicted 0.641 vs observed
    0.637). The top-300 prioritized outreach list captures 19.5% of
    conversions vs 10% for a random 300.
16. **MQL scoring** — content engagements, firmographic fit and intent
    score. Held-out AUC 0.720, log-loss 0.553, with the same calibration
    check.
17. **Account/cohort LTV** — discounted 36-month expected revenue from
    monthly revenue and monthly retention, averaged by signup cohort
    (12 cohorts). Mean LTV $2,116; implied CAC cap at 3:1 LTV:CAC is
    $705 — the sales-tiering/pricing input, computed not asserted.
    `b2b_growth_report()` returns PQL, MQL, calibration, prioritized
    list, cohort LTV and CAC cap in one dict.


## Results (seeded run — `python run_analysis.py`)

- 2,400 synthetic SMB customers; median time-to-value 11 days; adoption 68.5%.
- Retention 59.9% overall; expansion 58.7% of retained customers.
- Health mix: 993 Healthy / 1,006 Watch / 401 At-Risk.
- Churn model held-out: AUC 0.718, log-loss 0.596, accuracy 0.675.
- Expansion model held-out: AUC 0.711, log-loss 0.590, accuracy 0.673.
- DiD +0.077 and synthetic control +0.078 vs planted coverage effect +0.08.
- Lead conversion model held-out: AUC 0.697; top-300 follow-up list captures
  14.4% of expected conversions with $542,079 expected premium for $20,145 cost.
- Segments (k-means, k = 4): Loyal core 608 customers, 75.7% retention,
  mean NPS 7.86; Steady base 660, 64.2%, 5.46; Watch list 624, 61.9%, 6.23;
  At-risk 508, 32.9%, 3.66. Decision tree: tickets_90d 0.73 importance.
  OLS drivers of NPS: R² 0.34, features_adopted +0.42, weekly_logins +0.18.

## Run it

```bash
python run_analysis.py        # full end-to-end run, prints every result above
python run_text_demo.py       # feedback text analysis: sentiment by band, theme vs churn
python -m pytest tests/ -q    # 97 tests, all passing
```

Python 3.10+ standard library only; pytest is the only dev dependency.

## Behavior-change analytics (added Dec 11, 2026)

Built for the CVS Health Data Scientist, Analytics & Behavior Change
posting (R1126578). `customer_success/behavior_change.py` evaluates a
member behavior-change program end to end on a seeded synthetic panel
of 6,000 members (no real CVS, pharmacy, patient or member data; the
nudge effect is planted so estimates can be checked against the truth):

- **Randomized reminder nudge** — completion of a healthy action
  (refill adherence / preventive screening) rises 7.1 points,
  53.6% treated vs 46.5% control, p < 0.001, 95% CI [4.6, 9.6] points;
  SRM check on the split passes (p = 0.053).
- **Segment lifts** — low digital-engagement members gain most
  (+10.4 points, p < 0.001) vs high-engagement (+5.4 points), so the
  recommendation targets low-engagement members first; members with
  2+ chronic conditions gain +7.5 points.
- **Guardrail** — message opt-out does not move (1.24% vs 1.13%,
  p = 0.70), so the ship call clears both the effect and guardrail bars.
- **Targeting model** — logistic regression from scratch on control
  members only (no treatment leakage) ranks who completes unaided:
  held-out AUC 0.652; the lowest-propensity quintile completes at
  25.6% vs 46.5% overall, which is the nudge target list.
- `behavior_change_report()` returns the whole readout (effect,
  segments, guardrail, propensity, SHIP/HOLD recommendation) as a dict.

```bash
python -m customer_success.behavior_change   # full readout as JSON
python -m pytest tests/test_behavior_change.py -q   # 7 tests
```

Full suite after this update: 62 tests passing.

## Added for American Express Senior Analyst–Data Science, GSDS (Dec 11, 2026)

Servicing + conversational-AI analytics (`customer_success/servicing_ai.py`),
all synthetic and seeded; no real cardmember data and no real LLM calls
(the assistant is a deterministic keyword intent-classifier stand-in):

- 6,003 synthetic servicing contacts across 6 intents (dispute, payment,
  rewards, credit limit, fraud alert, travel notice); quality gate rejects
  2 duplicate ids and 1 missing-field row, leaving 6,000 clean contacts.
- Intent classifier evaluated per intent (accuracy 1.00 on the seeded
  templates — a stand-in check, not a production NLP claim).
- Assistant vs human A/B readout: resolution 79.5% vs 72.5% (+7.0 points,
  z = 6.32, p < 0.001, Wilson intervals reported), repeat-contact rate
  13.2% vs 15.3%, mean CSAT 4.06 vs 3.98, handle time 4.21 vs 7.52 min.
- Per-intent lifts with a guardrail: rewards/payment/travel gain most;
  fraud-alert and dispute contacts route to a human unless the assistant
  lift clears 5 points.

```bash
python -m customer_success.servicing_ai        # full readout as JSON
python -m pytest tests/test_servicing_ai.py -q # 4 tests
```

Full suite after this update: 66 tests passing.

## Added for Farmers Senior Associate Decision Scientist (Dec 12, 2026)

Direct & Strategic Partnerships decision science
(`customer_success/decision_science.py`), all synthetic and seeded; no real
Farmers data:

- 96 partner-months (4 channels x 24 months) with funnel, premium, spend,
  digital-share and prior-claims fields; quality checks confirm complete,
  valid lead -> quote -> bind funnels.
- EDA and multivariate driver model: OLS bind-rate model with quote rate,
  digital share, prior-claims rate and spend per lead (R-squared 0.877,
  MAE 0.015), plus correlation analysis.
- Partner segmentation by premium per lead and cost per bind: Agent Assist
  leads at $342.30 premium/lead; Strategic B is flagged Fix at $138.97.
- Seasonal time-series bind forecast (next 3 months: 2,156 / 2,225 / 2,243)
  with 6-month holdout MAE reported, and bind-rate drift monitoring
  (recent vs baseline drift +0.46 points, no alert).
- Plain-language recommendation naming where to grow and where to fix
  quote-to-bind quality before adding spend.

```bash
python -m customer_success.decision_science       # full readout as JSON
python -m pytest tests/test_decision_science.py -q # 8 tests
```

Full suite after this update: 74 tests passing.

## Added for DoorDash Senior Associate, Sales Analytics (Dec 14, 2026)

Sales Analytics / Strategy & Operations layer
(`customer_success/sales_analytics.py`), synthetic and seeded; no real
merchant or DoorDash data:

- SMB merchant acquisition funnel (4,000 accounts, 4 segments):
  contact -> meeting -> signed -> product adoption rates and value by
  segment (restaurant sign rate 58.3%, adoption 67.5%).
- Opportunity sizing: incremental accounts, gain, cost, net and ROI of
  a sales initiative, ranked by segment net value.
- Sales-test readout: two-proportion z-test with lift in points,
  p-value and a ship / no-ship call (demo: +5.5 points, p = 0.0093).
- OKR tracking (pct of target, on-track / at-risk) and a SQL-style
  GROUP BY rollup reconciled against the funnel totals.

```bash
python -m customer_success.sales_analytics        # full readout as JSON
python -m pytest tests/test_sales_analytics.py -q # 8 tests
```

Full suite after this update: 82 tests passing.

## Added for JPMorganChase Quant Analytics (Dec 14, 2026)

Quant analytics layer (`customer_success/quant_analytics.py`), synthetic
and seeded; no real customer or bank data:

- 6,000 synthetic customers in 4 segments with transaction, balance and
  digital-share fields; ETL quality gate rejects duplicate/negative/
  out-of-range rows with a reason.
- Segment KPI framework: engagement, revenue per customer, transactions
  and digital share (affluent engagement 59.6%, $502.93/customer).
- Propensity scoring with decile calibration (engagement 39.5% in the
  lowest decile rising to 58.3% in the highest).
- Campaign readouts that agree: A/B lift +5.65 points (z = 4.375,
  p < 0.001, ship) and matched-pair lift +5.63 points on 3,038 pairs,
  against a planted +6-point effect.
- SQL-style GROUP BY rollup reconciled to the customer count.

```bash
python -m customer_success.quant_analytics     # full readout as JSON
python -m pytest tests/test_quant_analytics.py -q # 8 tests
```

Full suite after this update: 90 tests passing.
