# Options Strategy Research

Research tooling for a systematic options trading team: acquire option
data, rebuild the volatility surface, check it for arbitrage, simulate
option strategies, and backtest a delta-hedged straddle the way a
research engineer would with a quantitative researcher — implement the
study, simulate the strategy, and hand the desk numbers it can trust.

Built as the role project for the DRW — Research Engineer (Options)
application (Greenwich, CT): systematic trading team, research studies,
strategy simulation, data acquisition / storage / visualisation, Python,
quantitative finance, Linux large-scale systems. Extended with the
market-making quote engine (section 5) for the Akuna Capital — Junior
Quantitative Developer & Strategist application (Chicago, IL): options
market making, production pricing code, market signals in trading
systems, rapid prototyping in Python. Extended with the parameter
search (section 7) for the SIG — Quant Developer, Trading Strategies
application (Bala Cynwyd, PA): searching for the optimal
parameterization of a delta-hedged straddle by tenor and hedge
frequency, ranked by average Sharpe ratio.

**All data is synthetic and seeded.** The underlying follows a seeded
geometric Brownian motion and option quotes are priced off a Black-Scholes
smile. No real market data is used, and nothing here is a claim about
any real firm, strategy, or return.

## What it does

1. **Data acquisition and storage** (`options/data.py`): simulates a
   252-day underlying path (seeded GBM) and builds an option chain —
   3 expiries (30/60/90 days) x 7 strikes x calls/puts — with bid/ask
   around a Black-Scholes mid. Both are written to disk
   (`demo_out/prices.json`, `demo_out/chain.csv`) and read back, so the
   pipeline consumes stored data exactly like a feed dump.
2. **Volatility surface** (`options/surface.py`): rebuilds implied vols
   by bisection, then runs the no-arbitrage checks a model-validation
   reviewer runs — call prices fall with strike, butterfly spreads are
   non-negative, total variance does not fall with expiry. The clean
   synthetic chain passes all three; the tests break each one on
   purpose and confirm the check fires.
3. **Strategy simulation** (`options/strategies.py`): expiry payoffs
   for a long ATM straddle, a covered call, and an iron condor,
   including breakevens and max gain/loss, plus an ASCII payoff diagram.
4. **Backtest** (`options/backtest.py`): daily delta-hedged long
   straddle over the price path — buy the ATM straddle, re-hedge delta
   every day with the underlying, close at expiry. Positions use only
   prices known up to the current day (no look-ahead); each hedge trade
   pays a per-trade cost. Reports total P&L, Sharpe, and max drawdown
   per trade, and aggregates a study of non-overlapping 30-day windows.
5. **Visualisation** (`options/visualize.py`): ASCII payoff diagrams
   and a daily P&L series exported as CSV.
6. **Market making** (`options/quoting.py`): a two-sided quote engine
   for one option — bid/ask around the Black-Scholes value with an edge,
   an inventory skew scaled by vega (long books quote lower mids), and a
   volatility-signal shift — plus a book that fills incoming buy/sell
   orders against the live quote and tracks cash, inventory, capture
   versus theoretical value, and mark-to-market P&L.
7. **Parameter search** (`options/search.py`): grids the delta-hedged
   straddle over tenor (30/60 days) and hedge frequency (every 1/3/5
   days), runs the full backtest study for each of the 6 combinations,
   and ranks them by average Sharpe ratio, then total P&L — the
   "search for the optimal parameterization" a Strategy Development
   desk runs before it commits to a setting. The backtest supports a
   `hedge_every` parameter: re-hedging less often saves transaction
   costs but leaves the position unhedged between re-hedges.

## Quick start

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
python3 run_demo.py            # writes demo_out/report.txt, chain.csv, prices.json, pnl.csv
python3 -m pytest tests/ -q    # 48 tests
```

## Demo output (seed 42)

- Underlying: 252 days, last close 152.71; chain: 42 quotes.
- Surface: 3 expiries; arbitrage breaks found: 0.
- Delta-hedged straddle study: 8 non-overlapping 30-day trades, 5 wins,
  total P&L +6.37, average Sharpe 0.92, worst drawdown -1.62; see
  `demo_out/report.txt` for per-trade P&L, Sharpe, and max drawdown.
- Market-making book: 40 seeded orders filled, closing inventory -30
  contracts, fresh quote visibly skewed (+1.05) against the short book.
- Parameter search (seed 42): best parameterization is a 60-day tenor
  hedged every 3 days — 7 trades, 6 wins, total P&L +8.35, average
  Sharpe 1.09, worst drawdown -1.76 — ahead of the daily-hedged 30-day
  baseline (8 trades, 5 wins, P&L +6.37, Sharpe 0.92).

## Honest limits

- Synthetic seeded data only; not a live feed, not a production system.
- Black-Scholes with constant rates and no dividends; the smile is a
  fixed quadratic, not fitted to market quotes.
- The backtest reprices options at the same constant vol every day, so
  it measures realised-vs-implied vol (gamma/theta) only — it does not
  model vol-surface moves, jumps, or liquidity.
- No C/C++ code: the posting lists low-level languages as a plus, and
  the author has no verified C/C++ production work, so none is claimed.
- Single-threaded, standard-library only; the large-scale, concurrent,
  low-latency systems in the posting are not reproduced at demo scale.
- The quote engine prices one option against a seeded order stream; it
  is a research simulation, not a production quoting system — no feed
  handlers, no exchange connectivity, no latency work.

## 8. Vault allocation & rebalancing (`options/vault.py`)

Extended for the Gauntlet — Quant Developer (Early Career) application:
vault strategy lifecycle work (research inputs, allocation, backtesting,
rebalancing, monitoring) modeled off-chain on synthetic seeded pools.

- **Eligibility / due-diligence gates**: minimum liquidity, maximum
  utilization, maximum risk score, positive yield.
- **Allocation**: risk-adjusted yield weights (APY / (0.25 + risk)) with a
  40% per-pool cap via water-filling and a 5% cash buffer for withdrawals.
- **Rebalancing**: trades only when weight drift breaches a 5-point band,
  with turnover costs (5 bps default) charged in the backtest.
- **Monitoring**: alerts for cap, utilization, liquidity and risk-score
  breaches, and for held pools missing from the feed.
- **Backtest**: 180 seeded days across 6 synthetic pools (lending, yield,
  RWA-style), weights set from prior-day states (no look-ahead); seeded run
  returns +4.36% over 180 days (9.03% annualized), 7 rebalances, 0 alerts.

Honest limits: all pools/yields are synthetic and seeded; this is an
off-chain research model — no onchain calls, no keys, no smart contracts,
and no claim of DeFi protocol experience. Test count is now 56
(`python -m pytest tests/ -q`).
