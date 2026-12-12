# ETF Premium & Hedge Analytics

An end-to-end Python toolkit (standard library only) for a fixed-income
ETF trading desk: indicative NAV and premium/discount monitoring,
creation/redemption arbitrage signals, hedge selection across rates,
credit and securitized exposures, and execution-cost analysis.

Built for Morgan Stanley's Fixed Income Division — Associate, ETF Desk
Quantitative Strategist, New York (Req JR046962, posted Dec 2, 2026):
the JD's core work is pricing tools for fixed-income ETFs, relative-value
assessment, inventory and hedging risk, execution-cost analysis, and
research for future algorithmic trading in fixed-income ETFs.

Extended Dec 7, 2026 for Optiver — Quantitative Strategist, Systematic
Credit & ETF Trading, New York (Greenhouse 8938568002, posted Dec 1,
2026): the JD's core work is credit alpha research, ETF arbitrage and
portfolio trading across single bonds, credit indices, ETFs and CDS —
CDX/iTraxx basis, ETF-vs-index relative value, RFQ/microstructure
signals, rigorous backtests with execution costs, slippage, market
impact and liquidity constraints, and a research framework of signal
libraries, fitters and backtesting engines.

**All market data is synthetic and seeded deterministically in code.**
No real ETF, CUSIP, price or position data appears anywhere, and nothing
here was used in production or by any real company.

## What it does

| Module | Morgan Stanley JD item |
|---|---|
| `etf_analytics/nav.py` | **Indicative NAV & premium/discount** — basket-valued iNAV per share, premium/discount in basis points, stale-bond flagging |
| `etf_analytics/arbitrage.py` | **Creation/redemption arbitrage** — premium vs creation cost (fees, basket spread, hedging cost), CREATE / REDEEM / HOLD signal |
| `etf_analytics/hedge.py` | **Hedge selection** — OLS hedge ratios on rates, credit and securitized factors, residual risk, hedge-effectiveness (R-squared) |
| `etf_analytics/execution.py` | **Execution costs** — effective spread, VWAP slippage, square-root-law market-impact estimate, venue comparison |
| `etf_analytics/report.py` | **Desk report** — plain-text and JSON summary of premium, arbitrage signal, hedges and execution costs |
| `etf_analytics/in_kind.py` | **In-kind orders & monitoring** — broker negotiation and capture per basket line, greedy rebalance to target weights, order monitor flagging stale or off-price orders |
| `etf_analytics/inventory.py` | **Inventory exposure & P&L** — sector exposure and concentration (HHI), one-day P&L split into carry and mark moves, DV01-limit sizing for new positions |
| `etf_analytics/credit_basis.py` | **Credit index basis & relative value** — cash-CDS basis per name, index spread vs weighted constituents, index basis, ETF premium net of index basis, index roll cost, DV01 hedge ratio, LONG/SHORT/FLAT basis signal |
| `etf_analytics/backtest.py` | **Backtesting engine** — daily signal backtest with spread, slippage, market impact and funding costs, liquidity position cap, Sharpe, max drawdown, hit rate, turnover, and stressed-cost scenarios |

The 60-day demo backtest runs on seeded synthetic data: the basis signal
is a weak predictor by construction (the return series adds noise several
times the signal edge), so the demo shows the engine's mechanics — cost
sensitivity across the 1x/2x/4x stress cases — not a claim that the signal
is profitable. Live use would fit signals on real market data.

## How it differs from the other projects in this repo

- `fixed-income-electronic-trading-engine` models dealer electronic-trading
  plumbing (order book, RFQ, OMS/STP) — market microstructure, not ETF
  pricing or arbitrage.
- `fixed-income-portfolio-risk-scenarios` prices a bond book and runs
  scenario P&L and VaR — portfolio risk, not ETF premium, creation units
  or hedge selection.
- `municipal-bond-pricing-risk` prices single municipal bonds (OAS,
  yield-to-worst) — instrument pricing, not ETF share pricing.
- `retail-equity-smart-order-router` routes equity orders across venues —
  equity execution, not fixed-income ETF valuation or hedging.

This project has a different idea and problem statement: the ETF share
itself — what it is worth (iNAV), what the market charges for it
(premium/discount), when the creation/redemption mechanism pays, and
which hedges actually cover its rates, credit and securitized exposures.

## Run

```bash
python -m pytest tests -q
python run_etf.py
```

The demo builds a synthetic 8-bond fixed-income ETF basket, prices the
iNAV, measures the premium, tests the arbitrage signal, fits hedge ratios
on 60 seeded days of returns, and compares execution venues. It then
negotiates a 3-line in-kind creation order with brokers (2 lines captured,
1 rejected on thin broker par, 80% fill rate), rebalances the book toward
70/30 target weights (2 trades, 21.0% turnover) and monitors the orders
to fill (1 stale unfilled order flagged at 45 minutes, 0 price breaches).

## Invesco update (Dec 6, 2026)

Built for Invesco's Associate Quant Developer–Fixed Income role
(Req R-15991, Downers Grove IL): the JD's core work is developing and
supporting a proprietary risk, flow and order optimization/monitoring
system, owning the In-Kind Order negotiation and capture process with
brokers, portfolio management, trading and technology, and handling ETF
orders and rebalances across Europe, Asia and the US. The new
`in_kind.py` module covers exactly that: per-line broker negotiation
(CAPTURED / RENEGOTIATE / REJECTED on price tolerance and par coverage),
a greedy rebalance to target weights with turnover measurement, and an
order monitor that flags stale unfilled orders and price breaches. The
rebalance is a deterministic greedy pass in standard-library Python —
not a Gurobi/CPLEX/SCIP linear-programming solve, which the JD lists as
a plus and this author has not used.

## Morgan Stanley update (Dec 6, 2026)

Built for a second application to Morgan Stanley's ETF Desk Quantitative
Strategist role (Req JR046962, New York): the JD asks the strategist to
analyze inventory exposures, trading activity and P&L, and to evaluate
hedge selection and position sizing. The new `inventory.py` module
covers exactly that on the residual desk book: market value and DV01
by sector, concentration (HHI and largest position), one-day P&L split
into carry (coupon accrued, actual/360) and mark-to-market, and a
DV01-limit check with headroom sized into the largest extra par that
fits. The demo book is a 5-position, $43,542,000 slice of the basket:
rates 49.53%, credit 29.84%, securitized 20.63%; largest position
UST 4.25% 2030 at 27.42% (HHI 0.2140); one-day P&L $58,911.11
(carry $5,911.11, mark $53,000.00); DV01 $34,500 of a $50,000 limit
(69.0% used), headroom fitting $19,375,000 more par at $0.0008 DV01
per $1 par.

## Optiver update (Dec 7, 2026)

Built for Optiver — Quantitative Strategist, Systematic Credit & ETF
Trading, New York (Greenhouse 8938568002, posted Dec 1, 2026). Two new
modules: `credit_basis.py` prices the credit-index basis (cash-CDS basis
per name, index spread vs weighted constituents, index basis, ETF premium
net of the index basis, index roll cost, DV01 hedge ratio, LONG/SHORT/FLAT
basis signal) and `backtest.py` is a signal backtesting engine (spread,
slippage, market impact and funding costs per trade, liquidity position
cap at 10% of average daily volume, Sharpe, max drawdown, hit rate,
turnover, stressed-cost scenarios). Verified Dec 7, 2026 on the seeded
demo: 3-name index spread 124.0 bps vs index 130.0 bps (index basis
6.0 bps); per-name bases +5.0 / -10.0 / +15.0 bps; ETF premium net of
basis 233.68 bps; roll cost 2.0 bps/month; liquidity cap $500,000 on $1m
vs $5m ADV; 60-day backtest 34 trades, total 5.96%, Sharpe 3.85, max
drawdown 1.56%, hit rate 63.9%, final equity $1,059,618.61 on $1m start;
stressed costs 1x 5.96%, 2x 4.35%, 4x 1.21%. 83 pytest tests pass
(67 earlier + 16 new).

Extended Dec 12, 2026 for Nasdaq ETF Solutions Data Engineer
(R0027520, Philadelphia, posted Dec 7, 2026): `holdings_pipeline.py`
adds an ETF holdings data pipeline — ingest validation (malformed /
missing-key / out-of-range rejection), last-wins deduplication per
fund/ticker/date, per-fund weight-sum completeness checks, and
top-holdings extraction for quantitative research. 5 new tests;
88 tests pass in the full suite. Synthetic data only.
