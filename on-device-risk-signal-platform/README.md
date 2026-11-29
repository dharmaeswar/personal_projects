# On-Device Risk Signal Platform

A self-service evaluation platform for on-device risk signals — the kind of
tooling a fraud-detection team for a payments service uses to build, check,
and ship risk models before they reach customers. It generates realistic
synthetic on-device signal events, validates the signal data, evaluates the
risk scorer, and writes a single report a team can act on.

**All data is synthetic and seeded.** No real device, user, or transaction
data is used, and nothing here is a claim about any real payment service or
any real fraud-detection system. The scorer is a transparent rules-based
stand-in, not a production model.

## What it does

- **Synthetic signal generation** (`risk_platform/signalgen.py`): seeded
  generator of on-device risk-signal events — device model, OS version,
  channel, merchant category, amount, new-device / night / cross-border
  flags, 1-hour transaction velocity, a risk score, and a fraud label.
  Fraud is rare (~4%) and scores higher on average, as in real traffic.
- **Data validation** (`risk_platform/data_quality.py`): completeness,
  range and value checks, duplicate event-id detection, and drift
  detection (population stability index) against a baseline batch. A
  quality gate passes only when every check passes.
- **ML evaluation** (`risk_platform/evaluation.py`): ROC-AUC, precision /
  recall / F1 at an operating threshold, confusion matrix, calibration by
  score decile (mean predicted vs observed fraud rate), and per-slice
  metrics by device model and channel so weak slices are visible.
- **Self-service platform** (`risk_platform/platform.py`): one call
  (`build_report`) runs quality checks then evaluation, marks evaluation
  numbers untrusted when the data fails its gate, and renders the report
  as JSON and as a readable text summary.

## Run it

```bash
python3 run_demo.py
```

This generates a 2,000-event baseline and a 2,000-event current batch,
runs the quality gate and the evaluation, and writes
`platform_report.json` and `platform_report.txt`.

## Tests

```bash
python3 -m pytest tests/ -q
```

28 tests covering the generator (determinism, ranges, fraud mix), the
data-quality checks (missing fields, bad values, duplicates, drift),
the evaluation math (ROC-AUC, confusion counts, calibration, slices),
and the platform report (gate pass/fail, untrusted marking, text output).

## Honest limits

- Synthetic data only; the generator, scorer, and evaluation run locally
  in-process. No real iOS frameworks, on-device code, or production data
  pipelines are involved, and no production fraud-detection work is claimed.
- The risk scorer is a simple weighted-rules stand-in used to exercise the
  evaluation harness, not a trained ML model.
