# Fixed-Income Portfolio Risk & Scenario Analysis Engine

A portfolio-level fixed-income risk engine built in Python (standard
library only) for an Investment Solutions team: it prices a multi-sector
bond book off a bootstrapped yield curve and reports portfolio risk,
yield-curve and credit-spread scenario P&L, historical VaR / expected
shortfall, and a stress-loss capital view. It was built for Franklin
Templeton's Software Engineer role in Pasadena (Req 867658): production-
grade fixed-income risk solutions for customized client needs, covering
portfolio risk, scenario analysis and regulatory capital, in Python, SQL
and Linux. Updated Dec 6, 2026 for Nomura's Senior Quantitative Analyst
(Fixed Income) role (Req 1348533000): added risk-driver attribution,
scenario P&L decomposition and a DV01 backtest for the portfolio risk
management, performance attribution and backtesting duties in that JD.
Updated Dec 6, 2026 for Deutsche Bank's Trading Quantitative Strategist
Senior Analyst role (Req R0460556): added a pre-trade module
(`fi_risk/pretrade.py`) — relative-value screening against seeded market
prices, pre-trade evaluation of a candidate trade, trade-flow summary,
PnL attribution in carry/rate/spread legs, and spread time-series
z-scores — for the pre-trade relative value, trading activity, trade
flow intelligence and PnL analysis duties in that JD.
Updated Dec 9, 2026 for BlackRock's Quantitative Investment Risk
Analyst, Fixed Income (Associate) role (Req R267386): added an
independent risk-oversight challenge module (`fi_risk/challenge.py`) —
limit checks (duration band, DV01 cap, sector concentration, worst
scenario loss), breach/watch flagging and a deep-dive summary for risk
meetings — for the RQA duties of independent constructive challenge of
portfolio risk taking, day-to-day risk management and regular risk
meetings with deep dives on risk and performance.
Updated Dec 14, 2026 for Western Alliance Senior ALM Analyst R14246: added synthetic ALM module (`fi_risk/alm.py`) — balance-sheet/NII forecast by line of business, FTP contribution, and -100 to +200bp rate scenarios with reconciliation checks. Updated Dec 10, 2026 for New York Life (NYLIM) Quantitative Research
Analyst, Senior Associate (Req 95486): added a strategic/tactical
asset-allocation module (`fi_risk/allocation.py`) — seeded multi-asset
returns, shrinkage covariance, capped inverse-vol strategic weights,
bounded tactical tilts, a walk-forward backtest with no lookahead, and
risk-forecast validation plus allocation-drift monitoring — for the
Python research toolkit, backtesting, and develop/validate/monitor
allocation and risk-forecasting model duties in that JD.

**All market data is synthetic and seeded in code.** No real issuer,
CUSIP, position or market data appears anywhere, and nothing here was
used in production or by any real company.

## What it does

| Module | JD item |
|---|---|
| `fi_risk/curves.py` | **Yield curve** — bootstraps zero rates from par yields, discount factors, parallel / steepener / flattener / twist shifts, half-open key-rate buckets |
| `fi_risk/bonds.py` | **Pricing & risk** — semiannual bond pricing off the curve plus spread, yield-to-maturity, effective duration/convexity by repricing, DV01, key-rate durations |
| `fi_risk/portfolio.py` | **Book** — loads the portfolio from CSV (SQL-style tabular source), market value, value-weighted duration/DV01, sector breakdown |
| `fi_risk/scenarios.py` | **Scenario analysis** — 9 named scenarios: parallel ±100bp, steepener, flattener, credit spreads +50/+100bp and a severe +200bp widening, MBS prepayment surge, combined rates-down/spreads-wide |
| `fi_risk/var.py` | **VaR & capital** — seeded 1-day historical VaR 95/99 and expected shortfall from DV01-implied P&L volatility; stress-loss capital requirement with concentration add-on |
| `fi_risk/attribution.py` | **Risk drivers, attribution & backtest** — DV01 split into rate (key-rate bucket) and spread (per-sector) drivers; combined-scenario P&L decomposed into rate, spread and interaction legs that reconcile to the total; 60-day seeded DV01 backtest against full repricing |
| `fi_risk/pretrade.py` | **Pre-trade relative value** — rich/cheap screen vs. seeded market prices (`data/market_prices.csv`) with implied spreads and sector z-scores; pre-trade evaluation of a candidate trade (price, duration, convexity, DV01, scenario P&L); trade-flow summary (buy/sell counts, net flow per sector, largest trade); PnL attribution in carry/rate/spread/residual legs; seeded spread history and z-scores for time-series analysis |
| `fi_risk/challenge.py` | **Independent risk challenge** — limit checks (duration band, DV01 cap, sector concentration, worst scenario loss) with BREACH/WATCH/PASS flags and a deep-dive summary (worst scenario, top DV01 sector, duration-driving key-rate bucket) for risk meetings |
| `fi_risk/allocation.py` | **Allocation research** — seeded equities/govt-bond/credit/cash returns, shrinkage covariance, capped inverse-vol strategic weights, bounded tactical tilts, walk-forward backtest (36m train / 12m hold, no lookahead), forecast-vs-realized vol validation, drift monitor |
| `fi_risk/report.py` | **Reporting** — plain-text and JSON risk reports for the business team |

## How it differs from the other projects in this repo

- `municipal-bond-pricing-risk` prices single municipal bonds (OAS, yield-to-worst, relative value) — instrument pricing, not portfolio risk.
- `term-structure-mbs-valuation` values single MBS pass-throughs with a Hull-White model — instrument valuation, not scenario analysis across a book.
- `pricing-risk-analytics-library` is a general derivatives pricing library (Black-Scholes, PDE, Monte Carlo) — pricing maths, not a portfolio risk system.
- `risk-reporting-automation` automates a daily risk-reporting workflow (ingest, limit checks, sign-off) — reporting operations, not risk analytics.

This project has a different idea and problem statement: portfolio-level
risk for an investment-solutions book — one engine that prices the whole
book, runs the scenario set the business asks for, and turns the worst
losses into a capital number.

## Run

```bash
pip install -r requirements.txt
python -m pytest -q tests/   # 71 tests
python run_risk.py            # text report on the seeded $90.6mm book
python run_risk.py --json     # JSON report
python run_risk.py --out risk_report.txt
```

## Demo result

`python run_risk.py` on the seeded 20-bond book (6 Treasuries, 6
investment-grade corporates, 4 agency MBS, 4 municipals):

- Market value $90,599,017; portfolio duration 9.10 years; DV01 $82,425 per 1bp
- Key-rate durations: 0–2y 0.23, 2–5y 1.14, 5–10y 3.69, 10–30y 4.04 years
- Worst scenario: Parallel +100bp, -$7,649,869 (-8.44%); severe credit spreads +200bp, -$7,052,686 (-7.78%); credit spreads +100bp, -$3,708,181 (-4.09%)
- 1-day VaR 95% $752,395, VaR 99% $1,141,629, expected shortfall 99% $1,373,799
- Capital requirement $14,702,555 (worst rate loss + severe spread stress loss, no concentration add-on); capital held at 5% of market value covers 0.31x — the report shows the shortfall plainly rather than hiding it
- Risk-driver attribution: rate DV01 $2,096 (0–2y), $10,351 (2–5y), $33,403 (5–10y), $36,575 (10–30y); spread DV01 $34,326 Agency MBS, $14,451 IG corporates, $7,424 municipals, $26,157 Treasuries
- Combined scenario (rates -100bp + spreads +50bp) decomposes exactly: rate leg +$8,922,262, spread leg -$1,902,612, interaction -$317,749, total +$6,701,901
- DV01 backtest over 60 seeded days: mean absolute error $2,100, max error $19,754, sign accuracy 100%, worst daily loss -$1,441,795
- Pre-trade screen (seeded market prices): cheapest IG-F-30Y (model 91.60 vs market 91.20, gap +0.40 pts, spread z +1.58); richest IG-E-15Y (gap -0.36 pts)
- Pre-trade check — BUY $5.0mm IG-C-10Y at 97.81: duration 7.56y, DV01 $3,698, worst scenario severe credit spreads +200bp at -$675,218
- Trade flow (seeded 6-trade tape): $30.5mm face, 4 buys / 2 sells; net flow IG corporates +$6.0mm, Agency MBS +$9.0mm
- IG-C-10Y implied spread 154.9bp vs its 60-day seeded history: z-score +1.57
- 30-day PnL attribution — $5.0mm IG-C-10Y, yields +25bp, spreads +10bp: carry +$22,603, rate -$91,390, spread -$36,811, residual +$846, total -$104,752

## Honesty notes

- The capital view is an **internal stress-loss view**, not a regulatory filing calculation: the requirement is the worst scenario loss plus the credit-spread stress loss, with a concentration add-on. No Basel/regulatory weights are claimed.
- The VaR history is seeded and deterministic; the daily P&L volatility is derived from the book's own DV01 and a stated 6bp daily yield-move assumption.
- The MBS prepayment surge shortens pass-through effective life by 25% and widens MBS spreads 75bp — a stated modelling choice, not a prepayment model fit to real data.
- The portfolio is loaded from CSV; the SQL in this author's record (complex SQL/PL/SQL at AMDOCS, SQL automation at Community Dreams Foundation) is the verified database work — this project uses a tabular file source, not a live database.
- The pre-trade screen compares model prices with **seeded synthetic market prices** (`data/market_prices.csv`), not real quotes; the trade tape in `run_risk.py` is a seeded demo, not real desk flow. The MBS prepayment surge shortens pass-through effective life by 25% and widens MBS spreads 75bp — a stated modelling choice, not a prepayment model fit to real data; the dedicated MBS prepayment work lives in `term-structure-mbs-valuation`.
- No Aladdin experience is claimed: Aladdin is a preferred qualification in the posting and a gap in the record (see the application NOTES.md).

- Allocation backtest (seeded 120 months, 7 annual rebalances, 84
  out-of-sample months): annualized return 1.93%, realized vol 1.71%,
  mean forecast vol 1.60%; forecast/realized vol ratio mean 1.25 across
  7 blocks (range 0.82–1.86, not flagged biased at the 0.35 threshold);
  strategic weights cap cash at 60%, equities ~11%, govt bonds ~16–20%,
  credit ~9–14%; drift vs first rebalance inside the 5% tolerance.
  Synthetic seeded data only — not a real allocation recommendation.

## Portfolio data reconciliation
`fi_risk/reconciliation.py` reconciles internal vs external portfolio positions:
missing-security, quantity, price and stale-price breaks, completeness reporting
against expected security lists, and asset-class market-value/weight summaries
for recurring portfolio reporting. 7 tests in `tests/test_reconciliation.py`;
65 tests pass in the full suite.
