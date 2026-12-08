# Underwriting Model Monitoring Suite

Monthly monitoring for a life-insurance underwriting AI model — the
pack an Underwriting & Product AI team runs to prove a predictive
model is still behaving: drift, stability, bias/fairness, and
post-issue experience, with a verdict and findings a governance
reviewer can act on.

Built for the **Manulife / John Hancock Data Scientist, Underwriting
& Product AI** role (JR26120273, Boston MA) — the JD's work, point for
point: evaluate and monitor AI and predictive-model performance,
stability, accuracy and risks; AI governance and model risk
management, including model validation, documentation and ongoing
monitoring; underwriting decisions, risk classifications and
post-issue experience; data drift, bias, fairness and stability
testing; dashboards and automated monitoring.

**All data is synthetic and seeded.** No real applicant, policyholder,
or insurer data is used, and nothing here is a claim about any real
book of business. No live model, cloud account, or database is needed:
Python standard library + pytest only.

## The problem

An underwriting model that was sound at approval time can go stale
quietly: the applicant mix shifts, scores drift, one group starts
getting declined more often, or the issued book claims differently
than the model priced. Each failure mode is caught by a different
check, and none of them shows up in a single accuracy number. This
suite runs all four lenses in one pass and writes the monitoring pack.

## What it checks

- **Data drift** (`underwriting_monitor/drift.py`) — Population
  Stability Index (PSI) and Kolmogorov–Smirnov statistic on the risk
  score, reference vs current month. PSI < 0.10 stable, 0.10–0.25
  watch, > 0.25 action.
- **Stability** (`underwriting_monitor/stability.py`) — mean/sd shift
  of the risk score, decision-mix shift (standard / rated / decline),
  and the underwriter override rate. A rising override rate means the
  model is losing the underwriters' trust even when scores look stable.
- **Bias and fairness** (`underwriting_monitor/fairness.py`) —
  adverse impact ratio (four-fifths rule, 0.80) and equal-opportunity
  difference (0.10) by sex, among applicants who turned out low-risk.
  Age band is reported too, flagged `info` — age is a lawful
  underwriting rating factor in life insurance, so its lower approval
  rate is expected and is not, on its own, a fairness failure.
- **Post-issue experience** (`underwriting_monitor/postissue.py`) —
  actual-to-expected first-year claims (0.80–1.25 band) and lapse rate
  by decision class. Post-issue outcomes track the applicant's true
  risk, not the model's (possibly biased) score, so a biased score
  shows up as mis-calibration.

## What the seeded runs show

| Run (2,000 applications each) | Verdict | PSI | A/E claims |
|---|---|---|---|
| Reference vs same-month book | PASS, 0 findings | 0.0135 | 0.839 |
| Reference vs drifted mix (older, higher-BMI applicants) | ACTION, 3 findings | 0.5664 | 0.861 |
| Biased scoring (+0.15 to one sex) | ACTION, fairness review | — | AIR 0.7957, below 0.80 |

The drifted run's findings name the check, the number, and the
threshold crossed — e.g. "Risk-score PSI 0.5664 exceeds the 0.25
action threshold — revalidate the model on the current mix."

## Run it

```bash
python run_monitor.py --month 2026-12 --n 2000 --out out
python run_monitor.py --month 2026-12 --n 2000 --drifted --out out-drifted
python run_monitor.py --month 2026-12 --n 2000 --biased --out out-biased
```

Each run writes `monitoring-pack.md` (the human-readable pack) and
`monitoring-pack.json` (the same pack as data) into the output
directory. Exit code is 0 on PASS/WATCH and 2 on ACTION.

## Tests

```bash
python -m pytest -q
```

**32 tests pass.** They cover the generator (seeding, decision
thresholds, drift/bias shifts), PSI/KS (identical, shifted, empty),
fairness (equal groups pass, biased book flagged, small groups
reported not dropped), stability and post-issue math, and the full
pack (stable book passes, drifted and biased books go to ACTION).

## Project structure

```
underwriting-model-monitoring-suite/
├── README.md
├── run_monitor.py                 # CLI: builds the monthly pack
├── underwriting_monitor/
│   ├── __init__.py
│   ├── data.py                    # synthetic underwriting book (seeded)
│   ├── drift.py                   # PSI + KS drift checks
│   ├── fairness.py                # adverse impact + equal opportunity
│   ├── stability.py               # score / decision-mix / override checks
│   ├── postissue.py               # actual-to-expected claims, lapse
│   └── report.py                  # pack assembly, verdict, renderers
└── tests/
    ├── test_data.py
    ├── test_drift.py
    ├── test_fairness.py
    ├── test_stability_postissue.py
    └── test_report.py
```

## Honesty notes

- The "model" is a deterministic risk-score rule over synthetic
  features, not a trained model — the suite monitors a model's
  *outputs*, which is exactly what ongoing monitoring does; a real
  model's scores plug into the same `run_monitor()` interface.
- Claim probabilities are small by design (first-year claims are
  rare), so the A/E ratio is noisier than the other checks at small
  book sizes; the pack reports the observed and expected counts next
  to the ratio so a reviewer can see that.
- Nothing here is production Azure, Databricks, or Power BI — the
  pack is rendered as Markdown/JSON, the format a dashboard or
  automated monitoring job would consume.
