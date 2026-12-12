# Term-Structure MBS Valuation

A small, dependency-light toolkit for interest-rate term-structure modeling
and US Agency MBS valuation, built the way a structured-products quant team
uses these models day to day:

- **Curve construction** (`curves.py`) — Nelson-Siegel and Svensson
  zero-curve fits to market yields (deterministic grid search over the decay
  parameters + least squares for the betas), discount factors, forward
  rates, and parallel bump scenarios.
- **Hull-White one-factor model** (`hull_white.py`) — short-rate model
  calibrated exactly to the initial curve via the standard
  `r(t) = x(t) + alpha(t)` decomposition; analytic zero-bond prices and
  Monte Carlo short-rate paths with pathwise discount factors.
- **Prepayment model** (`prepayment.py`) — PSA benchmark speeds (CPR ramp
  to 6% at month 30) scaled by a capped exponential refinancing-incentive
  multiplier driven by WAC minus the prevailing mortgage rate.
- **Pass-through pricing** (`mbs.py`) — monthly agency pass-through cash
  flows (net interest, scheduled principal, prepayments), static pricing on
  the curve, Monte Carlo pricing where each Hull-White path drives its own
  prepayments through the path's 10-year zero rate, and a bisection OAS
  solver.
- **Risk analytics** (`analytics.py`) — effective duration/convexity from
  curve bumps and named rate-scenario prices.
- **Prepayment model validation** (`prepay_validation.py`) — independent
  challenge of the agency prepayment model: turnover/refi decomposition,
  seasoning ramp, burnout decay, incentive-response monotonicity, and a
  forecast-vs-actual backtest with bias/MAE/RMSE and a tolerance check.
- **Model validation report** (`validation_report.py`) — the full
  validation battery a Model Validation Group runs on this model: OAS
  round-trip, Hull-White calibration vs. the input curve, the prepayment
  validation battery, sensitivity to PSA speed / volatility / rate shifts,
  Monte Carlo seed stability, and duration sanity — written up as a
  plain-text validation report with findings, a fit-for-use verdict, and
  a risk-based list of the model's limitations. Run it with
  `python run_validation_report.py` (writes `output/validation_report.txt`
  and `.json`).
- **PnL attribution** (`pnl_attribution.py`) — desk-style attribution of a
  holding-period PnL into carry, rates, spread (OAS) and prepayment, plus
  a residual. Each component reprices the same pool with one input changed,
  so the components sum exactly to the total PnL and the residual is zero
  up to floating-point noise. Run it with `python run_pnl_attribution.py`.
- **Prepayment-model tuning** (`prepay_tuning.py`) — fits the PSA speed
  that best reproduces observed monthly CPRs by deterministic grid search,
  reporting RMSE against the 100 PSA baseline so the tuning quality is
  visible.

## Run

```bash
pip install -r requirements.txt
python run_valuation.py   # fits a sample curve and values a $250mm pool
python run_pnl_attribution.py   # one quarter of PnL attribution + PSA fit
pytest                    # 57 tests
```

## Validation report (sample run)

```
Findings: 12 passed, 0 failed
Verdict: FIT FOR USE
```

Sample pool ($250mm, WAC 6.00%, net 5.50%, 100 PSA) vs. a market price of
101.25: OAS 88.2 bp with an exact round-trip reprice; Hull-White analytic
bonds reproduce the fitted curve to 0.0; static price falls as PSA rises
(109.9989 / 108.5493 / 106.6077 at PSA 50 / 100 / 200); Monte Carlo price
falls as volatility rises and stays within a 0.32 range across seeds at
200 paths. Limitations are stated in the report, not hidden: one-factor
rates, constant volatility, a PSA-benchmark prepayment model with no
loan-level attributes or mortgage credit, and a fixed 170bp mortgage
spread.

## Design notes

- Everything is deterministic given a seed: curve fits use fixed grids, and
  Monte Carlo uses `numpy.random.default_rng(seed)`.
- The prepayment model is a transparent benchmark model (PSA + incentive),
  not a loan-level econometric model; the PSA multiple and the incentive
  sensitivity are explicit parameters so results are easy to challenge —
  the same standard a validation team would apply.
- With Hull-White volatility set to zero, Monte Carlo pricing collapses to
  static curve pricing; the test suite uses that identity, plus the OAS
  round-trip, as its main correctness checks.

- **Best-execution loan allocation** (`loan_allocation.py`) — allocates loans
  to investor bids by best eligible price (FICO/LTV/DSCR eligibility,
  investor capacity), reports execution gain vs first-bid baseline.
  6 tests; full suite 63 passed.
