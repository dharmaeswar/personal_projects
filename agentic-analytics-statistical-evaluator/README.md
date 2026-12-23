# Agentic Analytics Statistical Evaluator

An agentic analytics pipeline whose claims are **statistically validated**,
not just stated. Three agents run a full analytics pipeline over a synthetic
two-arm experiment dataset — then a validator re-tests every claim with real
statistics and only the claims that survive get a PASS.

## The problem

Agentic AI can plan analyses, run code and write up findings fast. But an
agent that reports "significant" from one uncorrected p-value will also
report noise as a finding. This evaluator shows the missing layer: a
statistical validation gate between an agent's claims and the report.

## What it does

1. **Planner agent** turns the question into an ordered plan (describe,
   test primary, test secondary, test responder rate, test subgroup, validate).
2. **Analyst agent** runs the plan and states four claims from uncorrected
   p-values — the way an unchecked agent would.
3. **Validator agent** re-tests every claim with:
   - Welch's two-sample t-test and chi-square test (implemented from scratch,
     standard library only — no SciPy)
   - Bootstrap 95% confidence intervals for the mean difference
   - Cohen's d effect size and a power check
   - Bonferroni correction across all claims
   - A direct interaction test for subgroup claims ("helps group X even more"
     is an interaction claim, not a subgroup p-value)

## Run it

```bash
pip install -r requirements.txt
python run_evaluation.py     # prints the report, writes evaluation_report.txt
python -m pytest -q          # 53 tests (34 pipeline + 19 evals)
```

## Product experimentation (new, Nov 2026)

A product-experimentation layer on the same seeded dataset: power-based
A/B test design (sample size per arm, days to run), metric guardrails that
fail a rollout on a significant regression, O'Brien-Fleming sequential
monitoring so interim peeking stays safe, and a SHIP / DO NOT SHIP readout.
On the demo data the primary effect (+10.84, 95% CI (8.0, 13.68), power
1.0) ships with the guardrail passing; the design needs 98 users per arm
for a minimum detectable effect of 5.0.

## Agentic evals layer (new, Nov 2026 — Iterable Nova fit)

The same project now also evaluates *agent behaviour*, not just
analytics claims: `agentic_stats/evals.py` is an LLM-judge harness for
multi-turn agent trajectories, the way an agentic product has to be
evaluated before it ships.

- **Rubric judge** (`judge_trajectory`): scores a trajectory on
  grounding (answer claims backed by tool results), tool use (valid
  tools, required args, a result for every call), coherence (numbers
  in the answer match the evidence) and reasoning (reasoning steps
  cite the evidence). Hallucinated numbers and invalid tool calls are
  hard fails, whatever the mean score says.
- **Synthetic data pipeline** (`generate_synthetic_cases`): seeded
  benchmark of clean trajectories plus known-bad mutations —
  hallucinated claim, unknown tool, missing tool result, unsupported
  answer — each with an expected verdict.
- **Regression detection** (`detect_regression`): Welch t-test plus
  bootstrap 95% CI on the score difference, so a drop is only called
  a regression when it is real, not noise.
- **Failure diagnosis** (`diagnose_failures`): maps each failure to
  the fix it needs — prompt, tool, context, rubric, or harness.

```bash
python run_evals.py        # prints the report, writes evals_report.txt
python -m pytest -q        # 53 tests (34 original + 19 evals)
```

On the demo benchmark (10 seeded cases: 2 good, 8 mutated) the judge
agrees with the expected verdict on 10/10 cases, pass rate 20%, mean
overall score 0.836; the regression check against a second seeded run
finds no regression (mean diff +0.000, Welch p=1.0).

## Access propensity, wallet & attrition (added Nov 25, 2026)

`agentic_stats/access.py` adds the Digital-Agenda side of the same
statistical gate: propensity / ranking models for Access
opportunities, wallet and share-of-wallet models, and engagement /
attrition (time-to-event) analysis over a synthetic 240-client
interaction dataset (meetings, research reads, events, tenure).

- **Propensity** (`fit_logistic`, from scratch): test AUC **0.781**,
  train log-loss 0.393; calibration by decile, max gap 0.246.
- **Wallet** (`fit_ols`, from scratch): R² 0.811 train / 0.788 test;
  meetings, reads and events all carry positive weight, as the
  generator intends.
- **Attrition** (`kaplan_meier`, `attrition_by_engagement`):
  high-engagement clients attrite at 10.0% vs 34.3% for low
  engagement (chi-square 20.6, p < 0.001); 12-month survival 90.0%
  vs 65.7%.

Run it with `python run_access_eval.py` (writes
`access_eval_report.json`). Verdict on the seeded data: **PASS**.
Tests: 79 pytest tests pass (66 before + 13 new, Nov 27, 2026).

## Recommendation & personalization evaluation (added Nov 27, 2026 — Intuit AI Scientist 2 fit)

The Consumer Group AI role's second front is in-product recommendation
and personalization: the right guidance, products and next-best-actions.
`agentic_stats/recommendation.py` evaluates a personalised
next-best-action ranker against a popularity baseline on a seeded
synthetic catalog of 40 guidance cards (budgeting, taxes, invoicing,
payroll, saving) and 200 users with true topic affinities.

- **Rankers** — popularity baseline (global interaction counts) vs a
  content-based personalised ranker (the user's topic profile from their
  own history, times item quality; cold-start users fall back to the
  popularity order; items already seen are never re-recommended).
- **Metrics** — precision@5, recall@5 and NDCG@5 per user against
  held-out relevant cards from the user's top-2 topics.
- **Statistical gate** — the same Welch t-test + bootstrap 95% CI used
  elsewhere in this project, on per-user NDCG@5, plus a coverage
  guardrail (the personalised ranker must surface at least 25% of the
  catalog — a ranker that only ever shows a handful of cards is not
  personalisation).

Run it with `python run_recommendation_eval.py` (writes
`recommendation_eval_report.txt`). On the seeded data the personalised
ranker wins clearly: mean NDCG@5 **0.392 vs 0.111** for the baseline
(precision@5 0.377 vs 0.104, recall@5 0.377 vs 0.104), difference +0.281,
Welch t = 14.90, p ≈ 0, bootstrap 95% CI (+0.242, +0.318), and coverage
1.000 vs 0.125. Verdict: **SHIP**.

## Causal offline policy evaluation (added Nov 29, 2026 — Intuit Senior AI Scientist fit)

The Senior role's distinctive work is agentic system evaluation and
optimization: evaluating a new agent policy before it ships, with
Causal-ML, evaluation frameworks for non-deterministic workflows, and
explainable AI. `agentic_stats/causal.py` evaluates a candidate routing
policy (guided agent for complex tasks, quick answer otherwise) offline,
from 500 seeded logged rows under the old policy — which routed by
session volume, not by task difficulty.

- **Estimators** — IPW (known logging propensities), direct method
  (from-scratch logistic outcome model), and the doubly-robust (AIPW)
  estimator, with a bootstrap 95% CI on the DR improvement and an
  overlap diagnostic (propensity clipping at 0.05, effective sample
  size).
- **Non-deterministic workflow evaluation** — the policy is run 25
  times with its exploration noise and re-sampled outcomes, and the
  run-to-run mean and spread are reported, so the policy is judged on
  its distribution, not one lucky run.
- **Explainability** — permutation importance on the fitted outcome
  model: task complexity is the top driver (log-loss rise 0.0641),
  then sessions (0.0174); tenure carries no signal (0.0000).

Run it with `python run_causal_eval.py` (writes
`causal_eval_report.txt`). On the seeded data the target policy wins:
doubly-robust value **0.631 vs 0.566** for the logging policy
(IPW 0.617, direct 0.645), improvement +0.065, bootstrap 95% CI
(+0.007, +0.121), overlap clean (min propensity 0.274, ESS 469.2),
and 25/25 repeated runs beat the logging policy. Verdict: **SHIP**.
Tests: 89 pytest tests pass (79 before + 10 new, Nov 29, 2026).

## What the demo data shows (240 synthetic rows, seed fixed)

| Claim | Analyst says | Validator verdict | Why |
| --- | --- | --- | --- |
| C1 — treatment improves the primary outcome | p ≈ 1.7e-12 | **PASS** | CI (8.0, 13.7) excludes zero, d = 0.96, power 1.0 |
| C2 — treatment improves the secondary outcome | p ≈ 0.997 | **FAIL** | CI includes zero; there is no effect to find |
| C3 — treatment raises the responder rate | p ≈ 1.9e-05 | **PASS** | 59.2% vs 31.7% responders, survives Bonferroni |
| C4 — treatment helps high-baseline participants even more | p ≈ 1.3e-05 | **FAIL** | Interaction p = 0.13 — the subgroup effect matches the overall effect |

C4 is the instructive one: the subgroup p-value is tiny, but the claim is
"even more", and the interaction test shows there is no extra benefit. A
p-value on the subgroup alone cannot support that claim.

## Layout

- `agentic_stats/causal.py` — Causal-ML offline policy evaluation:
  IPW, direct method, doubly-robust estimator, bootstrap CI, overlap
  diagnostics, repeated-run evaluation, permutation importance (pure stdlib)
- `agentic_stats/access.py` — Access propensity (logistic regression),
  wallet OLS, Kaplan-Meier survival, attrition chi-square (pure stdlib)
- `agentic_stats/stats.py` — t-test, chi-square, bootstrap CI, Cohen's d,
  Bonferroni, power, interaction test (pure stdlib)
- `agentic_stats/experiments.py` — A/B test design, guardrails, O'Brien-Fleming
  sequential monitoring, experiment readout (pure stdlib)
- `agentic_stats/data.py` — deterministic synthetic two-arm dataset
- `agentic_stats/agents.py` — Planner, Analyst and Validator agents
- `agentic_stats/pipeline.py` — runs plan → analyse → validate → report
- `run_evaluation.py` — CLI runner
- `tests/` — pytest suite; reference values are textbook critical values
  (t = 2.228 at df = 10, chi-square = 3.841 at df = 1, both p = 0.05)

## Notes

- Everything is deterministic: same seed, same report, every run.
- The dataset is synthetic and invented — no real subjects or trial data.
- No claim is made about any production system; this is a local evaluation
  harness for agentic analytics workflows.

## GenAI platform product analytics (new, Dec 2026 — Visa Product Analyst fit)

A product-analytics layer for an internal generative-AI platform, the
analysis a Product Analyst on a GenAI platform team runs:
`agentic_stats/platform_analytics.py` generates seeded synthetic usage
(24 teams, 8 weeks, 5 workflows, 4 model providers) and computes the
adoption funnel (registered -> activated -> weekly-active), LLM eval
pass rates by workflow with Wilson 95% intervals, weekly KPIs (calls,
active teams, eval pass rate, cost per call), OKR progress against
targets with on-track flags, and RICE-style backlog prioritisation
(impact x confidence / effort). Run `python run_platform_analytics.py`.
All data is synthetic; no real platform, user, or model data.

## AI-enabled analytics (Dec 2026)
`agentic_stats/aflac_agentic.py`: prompt-engineering specs rendered as
markdown (Git-based, text-first), data quality / observability checks with
bad-data triage, trend insights for dashboards, accuracy evaluation of
AI-generated insights, and intelligent-automation opportunity sizing.
Synthetic data only; 10 tests in `tests/test_aflac_agentic.py`.
