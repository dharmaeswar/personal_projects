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
