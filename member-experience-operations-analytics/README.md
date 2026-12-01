# Member Experience Operations Analytics

End-to-end Operations Data Science for a fintech bank's Member Experience
organisation — the shape of system SoFi's Operations Data Science team
builds: KPI measurement (NPS, CSAT, resolution, member effort, FCR, AHT,
contact rate, escalation, manual review, turnaround), contact-journey
funnels, cohort and segmentation analysis, A/B testing of agent tooling,
quasi-experimental evaluation of an IVR redesign, and root-cause analysis
of member friction.

**Honest note:** all members, contacts and survey responses are synthetic
and seeded (see `member_ops/data.py`, seed 7). Ground-truth effects are
planted in the generator — a +7-point FCR lift from the new agent tooling
and a +10-point IVR containment lift for lending — so every estimate can be
checked against a known answer. This is a demo of the methods, not
production member data and not a claim of real contact-center experience
at any bank.

## What it does

- **Data** (`member_ops/data.py`) — 2,500 synthetic members and 9,000
  contacts over 12 weeks across phone, chat, IVR and chatbot, with product,
  intent, handle time, resolution, escalation, manual review, turnaround
  and survey (NPS/CSAT/effort) fields.
- **KPIs** (`member_ops/kpis.py`) — NPS, CSAT mean and top-2 rate,
  resolution rate, member effort, FCR, average handle time, contact rate
  per 1,000 members, escalation rate, manual review rate, turnaround
  median/mean, plus a one-call `kpi_dashboard`.
- **Funnel, cohort, segmentation** (`member_ops/funnel.py`) — contact
  journey funnel (contacts → self-serve contained → agent-handled →
  resolved → surveyed), repeat-contact rate, first-contact-week cohort
  repeat rates, and KPI tables split by product, channel or intent.
- **Experimentation** (`member_ops/experiments.py`) — two-proportion
  z-test, Welch t-test, per-variant sample-size calculation, sample-ratio
  mismatch check, an `ab_test` wrapper on the randomised agent-tooling
  flag, and a difference-in-differences estimator for the non-randomised
  IVR rollout. Standard library only: the t CDF uses a regularised
  incomplete beta function, so no SciPy dependency is needed.
- **IVR / conversational AI** (`member_ops/ivr.py`) — containment rate,
  deflection rate, fallback rate, task completion by intent, and member
  effort by channel.
- **Root cause** (`member_ops/rootcause.py`) — repeat-contact drivers,
  an unresolved-contact Pareto by intent, and a per-intent friction table
  (volume × unresolved rate) that ranks where to fix first.

## Verified results

- **Tests:** 26 passed, 0 failed (`python3 -m pytest -q`).
- **Demo** (`python3 run_demo.py`, 9,000 synthetic contacts): NPS −15.1,
  CSAT 3.95 (top-2 72.0%), resolution 68.7%, FCR 70.6%, AHT 431s,
  contact rate 3,600 per 1,000 members, escalation 9.2%, manual review
  7.9%, turnaround median 25.6h. Self-serve containment 36.1%,
  deflection 12.4%, fallback 63.9%.
- **A/B test — new agent tooling (weeks 7–12):** FCR +6.7 points
  (p=1.95e-06, 95% CI [+4.0, +9.5] points) against the planted +7.0;
  handle time −45s (p<0.001) against the planted −10%; escalation
  −2.3 points (p=0.010). SRM check clean (p=0.381).
- **Quasi-experiment — IVR redesign, lending vs others (DiD):**
  containment lift +9.8 points (95% CI [+0.7, +18.9]) against the
  planted +10.0; lending containment 37.4% → 47.0% while other products
  stayed flat (35.0% → 34.8%).
- **Root cause:** payments (22.8%) and disputes (20.0%) are the top two
  sources of unresolved contacts; disputes also carry the lowest
  resolution (62.1%) among intents.

## How to run

```bash
python3 -m pytest -q        # 26 tests
python3 run_demo.py         # full KPI dashboard + analyses
```

Python standard library only at runtime; pytest is the only dev
dependency (`requirements.txt`).
