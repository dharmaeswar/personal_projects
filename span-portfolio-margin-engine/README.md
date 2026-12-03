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

## How to run

```bash
pip install -r requirements.txt   # pytest only; runtime is stdlib
python run_margin.py              # compiles the C++ engine, runs everything
python -m pytest tests/ -q        # 11 tests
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

## Scope note

This is a simplified model: one scanning range per group, Black-Scholes
repricing (no stochastic vol, no smile), a fixed 16-scenario grid, and
spread credits as fixed rates rather than calibrated correlations. It
demonstrates the margin-engine shape — scenario grid, worst-loss
aggregation, cross-checking against an independent implementation, VaR
and stress overlays — not a production clearing calculation.
