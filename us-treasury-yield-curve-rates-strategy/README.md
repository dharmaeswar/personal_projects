# US Treasury Yield-Curve & Rates Strategy Research Tool

A Python (standard library only) research toolkit for a US Rates Strategy
desk: it fits a Nelson-Siegel curve to benchmark Treasury par yields,
analyses Treasury supply and demand from auction data, reads positioning
and technicals from yield history, screens tenors for relative value
against the fitted curve, and generates trade ideas and a plain-text
strategy note — the same workflow a rates strategist runs when writing a
research piece on Treasury supply/demand, market structure, positioning,
technicals and yield-curve analysis.

Built for the UBS — US Rates Strategist application (New York, Job
Reference #342042BR, Dec 2026): the JD asks for research notes and
strategy pieces on US rates markets, quantitative models of interest
rate dynamics to support trade recommendations, collaboration with
sales/trading/research desks, deep knowledge of US interest rate
markets, strong quantitative skills (statistical analysis, data
manipulation, financial modeling), Excel proficiency and familiarity
with programming languages.

**All market data is synthetic and seeded in code.** No real Treasury
yields, auction results, positions or market data appear anywhere, and
nothing here was used in production or by any real company. The tool
demonstrates the rates-strategy workflow (curve fitting, supply
analysis, technicals, relative-value screening, trade construction) on
seeded data; live use would re-fit on real market data.

## What it does

| Module | JD item |
|---|---|
| `rates/curve.py` | **Yield curve** — Nelson-Siegel fit by tau grid + least squares, zero-curve bootstrap from par yields, implied forwards, 2s10s / 5s30s / 2s5s10s fly |
| `rates/supply.py` | **Supply & demand** — auction calendar (size, bid-to-cover, tail), gross vs maturing vs net issuance, per-tenor demand flags, 0–100 supply-pressure score |
| `rates/positioning.py` | **Positioning & technicals** — z-scores vs history, 5-day momentum, RSI-style 0–100 oscillator, plain-words level/momentum reads |
| `rates/trades.py` | **Trade recommendations** — relative-value screen (CHEAP/RICH/FAIR vs fitted curve), 2s10s steepener/flattener, 2s5s10s butterfly, duration-underweight on heavy supply |
| `rates/basis.py` | **Cash-futures basis** — gross/net basis, carry, implied repo, cheapest-to-deliver, CTD switch when repo specialness is lost, DV01 hedge ratio, repo specialness, LONG/SHORT/FLAT basis signal |
| `rates/report.py` | **Research note** — plain-text strategy note: summary, fitted curve table, supply table, relative-value screen, trade ideas, risks |

## How it differs from the other projects in this repo

- `fixed-income-portfolio-risk-scenarios` is a portfolio-level risk engine (scenario P&L, VaR, capital) — it prices a bond book, it does not write strategy research or generate curve-trade ideas.
- `fixed-income-electronic-trading-engine` models a dealer e-trading stack (order book, RFQ, OMS/STP) — execution plumbing, not rates research.
- `municipal-bond-pricing-risk` prices single municipal bonds (OAS, yield-to-worst) — instrument pricing, not Treasury curve strategy.

## Run it

```bash
python run_demo.py        # prints the strategy note on the seeded curve
python -m pytest tests/ -q
```

## Verified results

- **Tests:** 21 passed, 0 failed (`python -m pytest tests/ -q`) — Nelson-Siegel fit recovers a known curve to under 1 bp RMSE; flat-par bootstrap returns a flat zero curve; supply totals reconcile (gross $306 bn, maturing $258 bn, net $48 bn); RSI bounds 0/50/100 verified; all trade-signal branches covered.
- **Demo** (`python run_demo.py`): seeded curve fits with RMSE 2.0 bp; 10y 4.18%, 2s10s 23 bp, 5s30s 61 bp, 2s5s10s fly -13.8 bp; supply pressure 38.6/100; 10y technicals z -1.73, RSI 25.5; three trade ideas (buy 2y cheap 3.0 bp, sell 3y rich 4.1 bp, buy the 5y belly).

## Honest limits (stated in the README and the note)

All yields, auctions and histories are synthetic and seeded, not real
market data. Nelson-Siegel smooths the curve and can miss kinks at
auction tenors; the bootstrap is a simplified annual-coupon teaching
approximation. The tool builds no live data feed, no execution system
and no client distribution — it is a research prototype, not a
production strategy platform. It is NOT claimed as job experience on
the resume: the macro-markets sales/trading/research job experience,
deep US rates-market knowledge and client research-note writing the JD
asks for stay gaps (see the application NOTES.md).

## Optiver update (Dec 7, 2026)

Built for Optiver — Quantitative Strategist, Systematic US Treasuries,
New York (Greenhouse 8938591002, posted Dec 1, 2026). New module
`rates/basis.py` prices the Treasury cash-futures basis: gross basis
(cash price minus futures price times the conversion factor), carry
(coupon earned minus repo funding, actual/360), net basis, implied repo
rate, cheapest-to-deliver selection, CTD-switch analysis when a bond
loses repo specialness, DV01 hedge ratios, repo specialness in bps, and
a LONG/SHORT/FLAT basis signal. Verified Dec 7, 2026 on the seeded
3-bond deliverable basket (futures 108.00, 60 days to delivery): net
bases +17.79 / +130.69 / -134.42 bps; CTD is the special 5.00% 2028
(implied repo 9.93% vs 2.0% actual repo, 250 bps of specialness); if its
specialness is lost (+9pp repo) the CTD switches to the 4.25% 2030;
DV01 hedge ratio 1.3333. 31 pytest tests pass (21 earlier + 10 new).
