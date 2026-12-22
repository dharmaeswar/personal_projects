# Expected Credit Loss Validation

IFRS 9 / CECL expected credit loss (ECL) validation toolkit in pure Python
(standard library only, plus pytest for tests). Built for the Barclays
Quantitative Analyst — Risk Modeler role: it covers the full workflow in
that job description — staging, ECL calculation, back-testing,
benchmarking, monitoring and SR 11-7-style documentation. A wholesale
rating-model validation module was added later for bank model-validation
roles covering internal rating systems (Citi Model Validator, AVP), and a
credit rating methodology scorecard module for a Moody's Analytics &
Modeling Analyst role (MQA/MMDG rating methodologies).

## What it does

- **IFRS 9 staging** — Stage 1 / 2 / 3 with significant-increase-in-credit-risk
  (SICR) triggers: 30+ days past due, or a credit-score drop of 100+ points.
  Stage 3 is default or 90+ days past due.
- **ECL math** — 12-month ECL (PD x LGD x EAD) for Stage 1, lifetime ECL for
  Stages 2 and 3 (Stage 3 uses PD = 1.0). CECL lifetime ECL for every loan.
- **Back-testing** — predicted IFRS 9 ECL vs realised losses: coverage ratio,
  mean absolute error, under-predicted loan count, breach flag when coverage
  sits outside [0.80, 1.25].
- **Benchmarking** — primary loan-level PD model vs a score-band challenger
  model, scored on the same realised losses by MAE.
- **Monitoring** — stage mix, coverage, top-10 ECL concentration, with breach
  flags (Stage 2 share > 20%, Stage 3 share > 5%, coverage breach,
  top-10 ECL share > 50%).
- **Wholesale rating validation** (`rating_model.py`) — a 10-grade master
  scale with calibrated PDs, validated against realised defaults:
  discriminatory power (accuracy ratio / Gini from the CAP curve),
  per-grade calibration with binomial z-tests and traffic lights,
  rating migration matrix and grade-distribution PSI for stability, and
  exposure concentration (top-10 share, HHI). The default simulation
  stresses the weakest grades, so calibration has a real finding to report.
- **Multifamily mortgage credit risk** (`multifamily.py`, added for the
  Freddie Mac Quantitative Analytics Senior — Multifamily Modeling role)
  — annual PD from DSCR and LTV through a logistic mapping, LGD from
  LTV (secured recovery), lifetime PD over the loan term, lifetime
  ECL = PD x LGD x EAD, a 10-grade internal risk rating, and a Monte
  Carlo portfolio simulation with a one-factor Gaussian copula
  (asset correlation 0.15) that gives expected loss and economic
  capital (99.9% VaR less expected loss). A DSCR-only challenger PD
  model is benchmarked against the primary DSCR+LTV model on the same
  realised defaults.

- **Rating methodology scorecard** (`scorecard.py`, added for the Moody's
  Analytics & Modeling Analyst role) — a transparent, replicable
  scorecard: structured financial factors (leverage, interest coverage,
  liquidity) plus fundamental/qualitative factors (profitability, scale,
  governance, industry position), each a 0-100 sub-score with a fixed
  weight, combine into one score that maps through fixed bands to a
  rating grade (Aaa-Ca) with an illustrative calibrated PD. Validation
  covers per-grade calibration (predicted PD vs observed default rate,
  binomial z-test, p-value, GREEN/AMBER/RED traffic lights),
  discriminatory power (AUC and Gini/accuracy ratio on the raw score),
  grade-distribution stability (PSI vs a baseline period), and a
  documentation/replicability summary dict pinning down every weight,
  band, PD, threshold and limitation. The default simulation stresses
  the B/Caa grades, so calibration has a real finding to report.

## Files

- `ecl_model.py` — staging, ECL, back-test, benchmark, monitoring.
- `portfolio.py` — deterministic synthetic loan portfolio (seeded) and
  realised-loss simulation.
- `rating_model.py` — wholesale obligor portfolio, master scale, rating
  validation (discrimination, calibration, migration, PSI, concentration).
- `scorecard.py` — rating methodology scorecard: weighted factors,
  score-to-grade mapping, calibration, AUC/Gini, PSI, documentation dict.
- `multifamily.py` — multifamily mortgage loans: DSCR/LTV PD model,
  LGD, lifetime ECL, risk grades, one-factor Monte Carlo simulation,
  economic capital, PD-model benchmarking.
- `run_validation.py` — entry script; prints and writes `validation_report.txt`.
- `tests/test_ecl.py` — 36 pytest tests.
- `tests/test_rating.py` — 15 pytest tests.
- `tests/test_multifamily.py` — 15 pytest tests.
- `tests/test_scorecard.py` — 12 pytest tests.

## Run

```bash
python3 run_validation.py
python3 -m pytest tests/ -q
```

## Example output (500-loan portfolio, seed 42)

- Stage counts: Stage 1 = 387, Stage 2 = 84, Stage 3 = 29
- IFRS 9 total ECL: $3,457,899.99; CECL total ECL: $4,349,308.05
- Back-test coverage ratio: 0.80; MAE per loan: $10,409.85
- Benchmark winner: challenger (MAE $9,593.14 vs primary $10,409.85) — the
  report names the gap honestly instead of hiding it.
- Monitoring flags: Stage 3 share 5.8% above the 5% limit; coverage at the
  lower bound.

## Example output (300 wholesale obligors, seeds 123 / 99)

- 17 realised defaults; accuracy ratio 0.83 (AUC 0.92) — the grades rank
  defaulters well.
- Grade distribution PSI 0.014 (stable); migration 75.3% unchanged,
  12.3% upgraded, 12.3% downgraded, no multi-notch moves.
- Calibration finding, reported as found: **grade 8 is RED** — observed
  default rate 25.0% vs calibrated PD 10.0% (z = +2.00, under-predicted),
  grade 9 AMBER. Rating verdict: **FAIL** on that one flag.
- Top-10 exposure share 6.7% — no concentration flag.

## Example output (200 multifamily loans, seeds 123 / 99 / 7)

- Total balance $6,058,829,977.43; lifetime ECL $330,374,122.77;
  simulated expected loss $326,448,798.90 — coverage ratio 1.01.
- Economic capital (99.9% VaR less expected loss) $610,894,631.28,
  10.1% of balance; top-10 ECL share 37.5%; ECL HHI 0.022.
- Grade distribution: grade 3: 27, grade 4: 64, grade 5: 42, grade 6: 27,
  grade 7: 21, grade 8: 6, grade 9: 12, grade 10: 1.
- PD benchmark: primary (DSCR+LTV) MAE 0.215 beats the DSCR-only
  challenger (MAE 0.232) — LTV adds predictive value. Verdict: PASS.

## Example output (400 synthetic scorecard issuers, seeds 42 / 7)

- Grade counts: Aaa 34, Aa 22, A 28, Baa 67, Ba 87, B 88, Caa 41, Ca 33;
  31 realised defaults.
- Discriminatory power: AUC 0.85, Gini/accuracy ratio 0.69 — the score
  ranks defaulters well below survivors.
- Grade-distribution PSI vs a prior-period baseline (seed 41): 0.027
  (stable).
- Calibration finding, reported as found: **grades B and Caa are RED** —
  observed default rates 14.8% vs predicted PD 3.5% (z = +5.75) and
  29.3% vs 9.0% (z = +4.53), both under-predicted; grade Ba is AMBER.
  Scorecard verdict: **FAIL** on those flags.

## Honest scope

The portfolios and realised losses/defaults are synthetic and seeded for
reproducibility — this is a validation-methods demo, not production credit
data. No IFRS 9 / CECL production experience is claimed: the toolkit shows
the methods (staging rules, ECL arithmetic, back-test and benchmark design,
rating calibration and discrimination testing) applied end to end with
tests. The scorecard weights, grade bands and PDs are illustrative values
invented for this demo — not Moody's or any agency's actual methodology,
criteria or default studies — and no rating-agency methodology experience
is claimed.
