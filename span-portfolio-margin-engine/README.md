# SPAN-Style Portfolio Margin Engine

A clearing-margin engine built for the **CME Group — Sr Quant Risk
Development Associate** role (Req 34997-1): the team builds production
pricing, margin and counterparty-exposure models for the Clearing House.
This project implements the core of that work end to end — a SPAN-style
scanning-risk margin calculation in C++17, cross-checked against an
independent Python reference, with historical-simulation VaR and stress
add-ons on top.

**All positions, prices and volatilities here are synthetic and seeded.**
No real market data, clearing-house data or proprietary SPAN code is used.
The scenario grid is a simplified teaching model *inspired by* SPAN, not
CME's proprietary implementation.

## What it does

- **C++17 core** (`src/margin_engine.cpp`, no external dependencies) —
  reads a portfolio of listed futures and options, reprices every position
  under a 16-scenario price/vol grid with Black-Scholes, and reports per
  commodity group: scanning risk (worst-scenario loss), worst scenario,
  and a short-option-minimum floor for naked short options.
- **Scenario grid** — price moves as a fraction of the scanning range,
  vol moves by ± one vol shift:

  | Scenarios | Price move | Vol move |
  |---|---:|---:|
  | 1 | 0 | 0 |
  | 2–3 | 0 | ±1 |
  | 4–7 | ±1/3 range | ±1 |
  | 8–11 | ±2/3 range | ±1 |
  | 12–15 | ±1 range | ±1 |
  | 16 | +1 range (extreme move) | 0 |

- **Initial margin** (`run_margin.py`) — sums group scanning risk,
  subtracts intercommodity spread credits (WTI/Brent 30% of the smaller
  risk, WTI/NatGas 10%), adds short-option minimums.
- **Historical-simulation VaR** (`margin/portfolio.py`) — seeded 1,000-day
  synthetic returns, full option revaluation, 95% and 99% 1-day VaR, with
  a check that initial margin covers 99% VaR.
- **Stress add-ons** — four stress scenarios (price −20%/+20% with vol
  +50%, price −10% with vol +100%, price −30% flat); any stress loss above
  initial margin becomes a stress add-on.
- **Independent cross-check** — the Python reference implementation
  (`margin/reference.py`) mirrors the C++ math exactly; the run fails
  unless every group agrees within 1e-6 relative.

## Results on the demo portfolio

Synthetic cleared energy book: 10 long WTI futures, 5 long WTI 80 calls,
5 short WTI 70 puts, 8 short Brent futures, 4 long Brent 79 puts,
20 long NatGas futures.

| | Amount |
|---|---:|
| WTI scanning risk | $67,663.07 |
| Brent scanning risk | $52,470.54 |
| NatGas scanning risk | $80,000.00 |
| Intercommodity spread credit | −$22,507.47 |
| Short option minimum | $6,250.00 |
| **Initial margin** | **$183,876.14** |
| 99% 1-day VaR | $52,403.93 (covered by margin) |
| Worst stress loss (−30% price) | $240,021.86 |
| Stress add-on | $56,145.72 |
| **Total margin with stress add-on** | **$240,021.86** |

Full numbers: `output/margin_report.json`, `output/margin_report.md`.

## Liquidity risk monitoring (new, Dec 2026 — CME Group Liquidity Risk Associate, Req 34883)

The liquidity desk's daily work, added on top of the margin engine for
the Liquidity Risk Associate role: daily liquidity risk monitoring,
liquidity stress testing, and the quantitative models behind them.
`liquidity/liquidity.py` (stdlib only) plus the `run_liquidity.py`
driver, which writes `output/liquidity_report.json/.md`:

- **GARCH(1,1) volatility forecast** — 1,000 seeded daily returns are
  generated from a GARCH(1,1) process; `fit_garch` re-estimates
  (alpha, beta) by grid search on the Gaussian log-likelihood (omega
  profiled out) and forecasts next-day vol. Fit on the demo series:
  alpha 0.08, beta 0.88 (true 0.08 / 0.90), forecast 18.91% annualised.
- **EVT tail risk** — peaks-over-threshold on the historical-simulation
  loss series: 95th-percentile threshold, Hill tail index, 99% VaR and
  Expected Shortfall. Demo: 49 exceedances, tail index 0.2288, 99% VaR
  $52,904, 99% Expected Shortfall $68,598 (cross-check: historical-sim
  99% 1-day VaR $52,404).
- **Liquidity stress testing** — every stress scenario becomes a
  variation-margin call; coverage is checked against liquid resources
  ($300,000 in the demo) as a liquidity coverage ratio with a funding
  gap and a breach flag per scenario. Worst outflow $240,022 (price
  −30% scenario), worst LCR 1.25x, no breach, funding gap $0.
- **Daily monitoring pack** — `run_liquidity.py` writes the JSON report
  and a Markdown summary with one line per scenario (VM call, LCR,
  funding gap, covered/breach), ready for a governance-committee pack.

## SBL collateral LTV methodology (new, Dec 2026 — Goldman Sachs AWM Private Bank)

Built for the **Goldman Sachs AWM | Private Bank | Capital Markets
Methodologies** roles (Analyst 189002 / Associate 189001, Dallas): the team
designs lending values and initial margins for financial collateral and
derivatives and manages the SBL and Margin portfolio. `margin/collateral.py`
adds the lending side of that work on top of the derivatives margin engine:

- **Haircuts and lending values** — per-asset-class haircuts applied to
  market value: Equities 25%, Fixed Income 10%, Structured Notes 35%,
  Funds 20%, Commodities 30%. These are illustrative methodology
  parameters for the demo portfolio, not Goldman Sachs' actual haircuts.
- **Loan-to-value** — portfolio LTV = outstanding loan / total lending
  value, checked against a 70% underwriting ceiling and a 75%
  maintenance level.
- **Margin-call monitoring** — when LTV breaches maintenance, the call is
  the exact top-up (cash repayment or fresh collateral) that restores LTV
  to maintenance: `loan − 0.75 × lending value`.
- **Stress scenarios** — five named shocks (single-factor and a broad
  sell-off) re-price the collateral pool, re-apply haircuts, and recompute
  LTV and margin call, so the worst case is visible before it happens.
- **Total requirement** — derivatives initial margin from the SPAN engine
  plus any collateral margin call, reported as one number.

## Results on the demo collateral portfolio

Synthetic UHNW pool: $4.0m equities, $3.0m fixed income, $1.5m structured
notes, $2.0m funds, $0.8m commodities; $6,000,000 loan.

| | Amount |
|---|---:|
| Market value | $11,300,000.00 |
| Lending value (after haircuts) | $8,835,000.00 |
| Portfolio LTV | 67.91% |
| Max loan at 70% ceiling | $6,184,500.00 |
| Headroom to ceiling | $184,500.00 |
| Margin call (75% maintenance) | $0.00 |
| Broad sell-off LTV | 81.44% |
| Broad sell-off margin call | $474,562.50 |
| **Total margin requirement (worst stress)** | **$658,438.64** |

Full numbers: `output/collateral_report.json`, `output/collateral_report.md`.

## How to run

```bash
pip install -r requirements.txt   # pytest only; runtime is stdlib
python run_margin.py              # compiles the C++ engine, runs everything
python run_collateral.py          # SBL collateral LTV, stress, margin calls
python run_liquidity.py           # GARCH forecast, EVT tail, liquidity stress test
python -m pytest tests/ -q        # 31 tests
```

`run_margin.py` compiles `src/margin_engine.cpp` with
`g++ -std=c++17 -O2` into `build/` (the binary is a build artefact, not
part of the repo) and writes `output/positions.tsv`,
`output/margins.tsv`, `output/scenarios.tsv` and the margin reports.

## Tests

- `tests/test_engine.py` — hand-computed C++ cases: single long future
  scanning risk is exactly qty × multiplier × scan range; hedged
  futures net to zero; short-option minimum is exactly
  5 × 1000 × 0.25 × 5 = $6,250; put-call parity holds to 1e-12; C++
  matches the Python reference on a mixed futures/options group; bad
  position kinds are rejected.
- `tests/test_var_stress.py` — VaR 99% ≥ VaR 95% and positive; stress
  losses non-negative with the −30% shock largest; spread credit is
  positive but smaller than total scanning risk; the full driver run
  produces a complete report with every reference check within 1e-6.
- `tests/test_collateral.py` — haircuts per asset class and rejection of
  unknown classes; lending-value math; portfolio totals ($11,300,000
  market, $8,835,000 lending); LTV 67.91% on a $6,000,000 loan; headroom
  $184,500 to the 70% ceiling; no margin call inside maintenance; exact
  $373,750 call on a $7,000,000 loan; broad sell-off LTV 81.44% with a
  $474,562.50 call; single-factor shocks all smaller than the broad
  sell-off; the collateral runner produces its JSON report.
- `tests/test_liquidity.py` — GARCH fit recovers alpha 0.08 / beta 0.90
  within 0.05 and is deterministic; forecast vol tracks realised vol;
  EVT Expected Shortfall exceeds 99% VaR, which exceeds the 95%
  threshold; too few exceedances are rejected; liquidity stress is
  covered with $1,000,000 resources and breaches with $1,000; the
  liquidity driver produces a complete JSON report with no breach.

## Scope note

This is a simplified model: one scanning range per group, Black-Scholes
repricing (no stochastic vol, no smile), a fixed 16-scenario grid, and
spread credits as fixed rates rather than calibrated correlations. It
demonstrates the margin-engine shape — scenario grid, worst-loss
aggregation, cross-checking against an independent implementation, VaR
and stress overlays — not a production clearing calculation.

## Prime client risk view (new, Dec 2026 — Goldman Sachs GBM Prime Risk Strats Analyst, role 191146)

The prime desk's daily client-risk monitoring, added on top of the margin
engine for the Prime Risk Strats Analyst role. `margin/prime.py` (stdlib
only) plus the `run_prime.py` driver, which writes
`output/prime_report.json`:

- **Delta-adjusted exposures** — gross and net notional by commodity
  group; options enter through a bumped-revaluation delta, futures at
  full notional.
- **Concentration** — Herfindahl index over gross group shares and the
  largest single-group share, flagged when it breaches a 60% limit.
- **Leverage and margin call** — gross exposure over client equity, and
  `max(0, required margin - equity)` as the call due.
- **P&L attribution** — a price/vol move split into price effect, vol
  effect and a residual term that reconciles exactly to the
  full-revaluation P&L.

Demo run (synthetic book, $250k client equity, $183,876.14 required
margin): gross exposure $2,409,904.50, top group WTI at 41.4% (HHI
0.345, no breach), leverage 9.64x, no margin call, $66,123.86 excess
equity; a -5% price / +25% vol move attributes -$42,082.47 to price,
+$5,006.74 to vol and -$1,463.65 residual, total -$38,539.38.
Covered by `tests/test_prime.py` (7 tests; 38 in the full suite).
