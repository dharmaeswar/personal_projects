# Cross-Asset Model Validation Suite

A regression-validation framework for pricing and risk models across three
asset classes — **interest rates, FX, and equity**. It encodes the analytic
invariants every correct implementation must satisfy (parities, no-arbitrage
bounds, monotonicity, curve properties) and evaluates them over parameterized
stress and scenario grids defined in YAML. Any breach is reported before the
offending model change is merged, instead of surfacing downstream in pricing
or risk numbers.

Built with pure Python 3.12 + NumPy + PyYAML. No other dependencies.

## What it checks

| Asset class | Models under test | Invariants |
|---|---|---|
| Interest rates | Discount curve (log-linear DF interpolation), par-yield bootstrapping, Vasicek short-rate bond pricing | DFs in (0, 1]; DFs strictly decreasing; bootstrapped curve reprices par bonds to par; zero-coupon prices within (0, face]; Vasicek price → face as τ → 0; Vasicek price decreasing in the short rate |
| FX | Outright forwards, Garman–Kohlhagen options | Covered interest-rate parity (forward vs. curve-implied forward); put–call parity across strikes; forward increasing in the domestic rate |
| Equity | Black–Scholes calls/puts and deltas | Put–call parity across strikes; call and put no-arbitrage bounds; call monotonicity in strike and spot; delta bounds ([0, 1] calls, [−1, 0] puts) |

## Project structure

```
cross-asset-model-validation-suite/
├── configs/
│   └── scenarios.yaml          # base inputs + stress grids (rate / vol / spot shocks)
├── model_validation_suite/
│   ├── __main__.py             # CLI: python -m model_validation_suite
│   ├── models/
│   │   ├── rates.py            # DiscountCurve, bootstrap, Vasicek bond price
│   │   ├── fx.py               # FX forward, Garman-Kohlhagen
│   │   └── equity.py           # Black-Scholes price and delta
│   ├── invariants/
│   │   ├── framework.py        # registry, Outcome, scenario runner
│   │   ├── rates_invariants.py
│   │   ├── fx_invariants.py
│   │   └── equity_invariants.py
│   ├── scenarios.py            # YAML loading + grid expansion
│   ├── report.py               # JSON / CSV pass-fail summaries
│   ├── market_risk/            # VaR, stress tests, daily exposure report
│   │   ├── portfolio.py        # positions, sensitivities, VaR, expected shortfall
│   │   ├── stress.py           # named stress scenarios + what-if shocks
│   │   └── report.py           # daily exposure summary (JSON / CSV)
│   └── monitoring/             # PSI / KS drift checks on live model outputs
├── tests/                      # pytest suite (models, framework, reporting)
├── run_validation.py           # convenience wrapper around the CLI
├── run_market_risk_demo.py     # seeded daily market-risk review
├── run_monitoring_demo.py      # seeded drift-monitoring demo
└── requirements.txt
```

## Running the suite

```bash
pip install -r requirements.txt

# Full run over configs/scenarios.yaml (writes reports/summary.json + summary.csv)
python -m model_validation_suite
# or
python run_validation.py --config configs/scenarios.yaml --out-dir reports

# Tests
python -m pytest tests/ -q
```

The CLI exits with status 1 if any check fails, so it can gate a CI pipeline
or a pre-merge hook.

## Ongoing monitoring (added Dec 2026)

Validation proves a model is correct on the day it ships; monitoring proves
it stays correct. `model_validation_suite/monitoring/` compares a model's
current outputs against the baseline recorded at validation time:

- **Population Stability Index (PSI)** — below 0.10 the output population
  is stable, 0.10–0.25 warns, above 0.25 breaches and the model needs review.
- **Two-sample Kolmogorov–Smirnov statistic** — the largest gap between the
  baseline and current empirical distributions, a second, scale-free view.
- `drift_check(baseline, current)` returns one pass / warn / breach verdict
  per model; `monitor_models` runs it across models and `monitoring_report`
  summarises counts and breaches as a plain dict for JSON or a dashboard.

```bash
# Seeded demo: rates stable, FX drifted mildly, equity drifted badly
python run_monitoring_demo.py   # writes reports/monitoring.json; exits 1 on breach
```

All demo data is synthetic and seeded (seed 42). Nothing here describes a
real model, portfolio, or production number.

## Market-risk analytics (added Dec 2026)

Validation checks the models; this module reviews the book those models
price. `model_validation_suite/market_risk/` turns a cross-asset
portfolio (rates, equities, FX, securitized, crypto) into the numbers a
Market Risk associate reviews every morning:

- **Factor sensitivities** — DV01 for rates and securitized books, delta
  for equities, FX and crypto, vega for volatility, aggregated across
  the book and by asset class.
- **Value-at-Risk** — historical VaR (95% / 99%) and parametric VaR from
  a seeded 250-day return history, plus expected shortfall, the average
  loss beyond VaR.
- **Stress testing and what-if scenarios** — seven named shocks (rate
  moves, equity sell-off, FX move, vol spike, combined and stagflation
  shocks) applied through the linear sensitivities, with the P&L impact
  per asset class and in total; the worst scenario is named explicitly.
- **Daily exposure report** — one plain-dict summary (exposures, VaR,
  expected shortfall, worst scenario) written as JSON and CSV for
  senior-stakeholder reporting.

```bash
# Seeded demo: $115m five-asset-class book, 250 daily returns
python run_market_risk_demo.py   # writes reports/daily_exposure.json + .csv
```

Seeded demo output: 95% VaR $1,393,359 (1.21% of market value), 95%
expected shortfall $1,776,130, 99% VaR $2,185,803; worst stress scenario
is a 100bp rate drop at -$5,900,000, ahead of a 20% equity sell-off at
-$5,600,000. All demo data is synthetic and seeded (seed 42). Nothing
here describes a real portfolio, position, or production number.

### Example output

```
Cross-Asset Model Validation Suite
Config:    configs/scenarios.yaml
Scenarios: 22
Checks:    96  Passed: 96  Failed: 0  Pass rate: 100.0%
  equity   45/45 passed
  fx       27/27 passed
  rates    24/24 passed

Wrote reports/summary.json
Wrote reports/summary.csv
```

### Summary reports

Every run writes two artifacts into `reports/`:

- **`summary.json`** — totals, pass rate, per-asset-class breakdown, the full
  result list, and a `breaches` array with measured value vs. limit and a
  human-readable detail for each failure.
- **`summary.csv`** — one flat row per check
  (`scenario_id, asset_class, invariant, status, measured, limit, detail`).

Both use stable schemas designed for dashboard ingestion — e.g. loading
`summary.csv` into **Power BI** gives a live pass/fail dashboard of model
regression coverage by asset class and scenario.

## Scenario grids

`configs/scenarios.yaml` holds base model inputs per asset class plus shock
grids — parallel curve shifts in basis points for rates, and spot × vol shock
combinations for FX and equity. The runner expands each grid (Cartesian
product) and evaluates every invariant of that asset class at every grid
point. Adding stress coverage means adding values to the YAML — no code
changes — and runs are fully repeatable from the config alone.

## Adding a new model or invariant

The framework is a registry: an invariant is one decorated function that
receives the scenario context dict and returns an `Outcome`.

```python
# model_validation_suite/invariants/rates_invariants.py
from .framework import Outcome, invariant

@invariant("rates", "forward_rates_positive",
           "Implied forward rates stay positive across the curve.")
def forward_rates_positive(ctx):
    curve = ctx["curve"]
    # ... compute the measured quantity and compare it with its limit ...
    return Outcome(passed=worst <= 0.0, measured=worst, limit=0.0,
                   detail=f"largest negative forward: {worst:.3e}")
```

Registering the function is enough — the runner, the JSON/CSV reports and the
CLI pick the new check up automatically for every scenario of that asset
class. New models follow the same pattern: add the pricer under
`models/`, add its invariants under `invariants/`, and extend the YAML grid.

## Clearing margin, stress testing and backtesting

`model_validation_suite/margin/` covers the clearing-house side of the
same validation discipline: how much margin a portfolio of cleared
derivatives needs, how it behaves under stress, and whether the margin
held would have covered realised losses.

- **Historical VaR / expected shortfall** — order-statistic VaR (the
  `ceil(c*n)`-th smallest loss, exactly reproducible from the sorted
  sample) and the mean loss at or above it.
- **Parametric and Cornish-Fisher VaR** — normal VaR plus a skew /
  excess-kurtosis adjustment, so fat-tailed return distributions raise
  the requirement instead of being assumed away.
- **Stress scenarios** — first-order (delta) portfolio P&L under named
  shocks per underlying; the worst scenario loss feeds the margin.
- **Margin requirement** — `max(VaR, worst stress loss, floor)`.
- **Backtesting** — breach counts and the Kupiec proportion-of-failures
  likelihood-ratio test with its p-value (chi-squared, 1 dof).

```bash
python -m pytest tests/test_margin.py -q
python run_margin_demo.py   # synthetic 3-asset portfolio, seeded
```

Limits, stated plainly: stress P&L is delta-only (no gamma or
cross-gamma terms); the demo portfolio and returns are synthetic and
seeded; nothing here is a real clearing member, portfolio, or OCC
margin number.

## License

MIT

## Equity derivatives desk controls (Dec 19, 2026)
`model_validation_suite/equity_derivatives/controls.py` adds synthetic
front-office controls: up-and-out barrier and autocallable structured-note
payoffs, bounded Black-Scholes delta checks, trade lifecycle transition
validation (DRAFT to SETTLED), and a release gate returning every blocker
(tests, parity tolerance, limit breaches, owner approval). Covered by
`tests/test_equity_derivatives.py`. Synthetic only; no real desk or trade.

## VaR time-series quality (Dec 20, 2026)
`model_validation_suite/market_risk/timeseries.py` adds market-data
time-series quality for VaR: robust MAD outlier detection, variance-break
flags, short-gap missing-data imputation, A-D series grading, Average
Daily Trading Volume, and historical-simulation VaR from cleaned returns
with an audit report. Covered by `tests/test_var_timeseries.py`
(111 tests total). Synthetic data only.
